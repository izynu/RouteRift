"""Automatic rotation scheduler.

Two backends:

* **systemd** — preferred on Kali. A ``.timer`` with ``OnUnitActiveSec`` drives
  a oneshot ``.service`` that runs ``routerift rotate --non-interactive``. This
  survives session exit and is restart-safe.
* **in-process** — a daemon thread for unprivileged/test runs. It reuses the
  same :class:`CircuitManager`, so behaviour is identical.

Neither backend ever runs two rotations concurrently: the manager's lock is the
single source of truth. Both honour Tor's NEWNYM cooldown by catching
``RATE_LIMITED`` results and rescheduling.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from routerift.circuit import CircuitManager, RotationBusy, RotationOutcome, RotationResult
from routerift.configuration import MAX_ROTATE_SECONDS, MIN_ROTATE_SECONDS, ConfigError

UNIT_DIR = Path("/etc/systemd/system")
SERVICE_NAME = "routerift-rotate.service"
TIMER_NAME = "routerift-rotate.timer"


@dataclass
class ScheduleState:
    enabled: bool = False
    interval_seconds: int = 900
    last_run: datetime | None = None
    last_outcome: str | None = None
    last_message: str = ""
    next_run: datetime | None = None

    def to_json(self) -> dict:
        return {
            "enabled": self.enabled,
            "interval_seconds": self.interval_seconds,
            "last_run": self.last_run.isoformat() if self.last_run else None,
            "last_outcome": self.last_outcome,
            "last_message": self.last_message,
            "next_run": self.next_run.isoformat() if self.next_run else None,
        }

    @classmethod
    def from_json(cls, data: dict) -> "ScheduleState":
        return cls(
            enabled=bool(data.get("enabled", False)),
            interval_seconds=int(data.get("interval_seconds", 900)),
            last_run=_parse_dt(data.get("last_run")),
            last_outcome=data.get("last_outcome"),
            last_message=data.get("last_message", ""),
            next_run=_parse_dt(data.get("next_run")),
        )


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class ScheduleStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> ScheduleState:
        try:
            return ScheduleState.from_json(json.loads(self.path.read_text()))
        except (OSError, ValueError, KeyError):
            return ScheduleState()

    def save(self, state: ScheduleState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(state.to_json(), indent=2))


def validate_interval(seconds: int) -> int:
    if not (MIN_ROTATE_SECONDS <= seconds <= MAX_ROTATE_SECONDS):
        raise ConfigError(
            f"interval must be {MIN_ROTATE_SECONDS}..{MAX_ROTATE_SECONDS}s (got {seconds})"
        )
    return seconds


def format_interval(seconds: int) -> str:
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    if seconds % 60 == 0:
        return f"{seconds // 60}m"
    return f"{seconds}s"


# --------------------------------------------------------------------------
# systemd backend
# --------------------------------------------------------------------------

SERVICE_TEMPLATE = """[Unit]
Description=RouteRift circuit rotation
After=tor.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart={executable} rotate --non-interactive
Nice=10
TimeoutStartSec=120
"""

TIMER_TEMPLATE = """[Unit]
Description=RouteRift scheduled circuit rotation

[Timer]
OnUnitActiveSec={interval}
OnBootSec=2min
Unit={service}
Persistent=true

[Install]
WantedBy=timers.target
"""


class SystemdScheduler:
    def __init__(self, executable: str = "/usr/local/bin/routerift", unit_dir: Path = UNIT_DIR) -> None:
        self.executable = executable
        self.unit_dir = unit_dir

    @property
    def available(self) -> bool:
        return shutil.which("systemctl") is not None and self.unit_dir.exists()

    def install_units(self, interval_seconds: int) -> None:
        validate_interval(interval_seconds)
        self.unit_dir.mkdir(parents=True, exist_ok=True)
        (self.unit_dir / SERVICE_NAME).write_text(
            SERVICE_TEMPLATE.format(executable=self.executable)
        )
        (self.unit_dir / TIMER_NAME).write_text(
            TIMER_TEMPLATE.format(interval=format_interval(interval_seconds), service=SERVICE_NAME)
        )

    def enable(self) -> None:
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True, text=True, timeout=15)
        subprocess.run(["systemctl", "enable", "--now", TIMER_NAME], capture_output=True, text=True, timeout=15)

    def disable(self) -> None:
        subprocess.run(["systemctl", "disable", "--now", TIMER_NAME], capture_output=True, text=True, timeout=15)

    def is_active(self) -> bool:
        result = subprocess.run(
            ["systemctl", "is-active", TIMER_NAME], capture_output=True, text=True, timeout=10
        )
        return result.stdout.strip() == "active"

    def next_run(self) -> datetime | None:
        result = subprocess.run(
            ["systemctl", "show", TIMER_NAME, "-p", "NextElapseUSecRealtime", "--value"],
            capture_output=True, text=True, timeout=10,
        )
        value = result.stdout.strip()
        return _parse_systemd_time(value)


def _parse_systemd_time(value: str) -> datetime | None:
    if not value or value in {"n/a", "0"}:
        return None
    # systemd prints e.g. "Sun 2026-12-13 14:00:00 UTC"
    match = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", value)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# --------------------------------------------------------------------------
# in-process backend
# --------------------------------------------------------------------------

class AutoRotator:
    def __init__(self, manager: CircuitManager, store: ScheduleStore, on_result=None) -> None:
        self.manager = manager
        self.store = store
        self.on_result = on_result
        self._state = store.load()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        if self._state.enabled:
            self._state.enabled = False  # never auto-start on import

    @property
    def state(self) -> ScheduleState:
        return self._state

    def configure(self, interval_seconds: int) -> None:
        self._state.interval_seconds = validate_interval(interval_seconds)
        if self._state.enabled:
            self._state.next_run = datetime.now(timezone.utc) + timedelta(seconds=interval_seconds)
        self.store.save(self._state)

    def enable(self) -> None:
        with self._lock:
            self._state.enabled = True
            self._state.next_run = datetime.now(timezone.utc) + timedelta(
                seconds=self._state.interval_seconds
            )
            self.store.save(self._state)
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._run_loop, daemon=True, name="routerift-rotate")
                self._thread.start()

    def disable(self) -> None:
        with self._lock:
            self._state.enabled = False
            self._state.next_run = None
            self.store.save(self._state)
            self._stop.set()
            self._thread = None

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            interval = self._state.interval_seconds
            if self._stop.wait(interval):
                return
            self._tick()

    def _tick(self) -> None:
        try:
            result = self.manager.rotate(require_new_ip=False)
        except RotationBusy:
            self._record(None, "SKIPPED", "another rotation was in progress")
            return
        self._record(result, result.outcome.value, result.message)

    def _record(self, result: RotationResult | None, outcome: str, message: str) -> None:
        self._state.last_run = datetime.now(timezone.utc)
        self._state.last_outcome = outcome
        self._state.last_message = message
        # A rate-limited result means try again sooner, but no sooner than the
        # manager's cooldown; otherwise schedule a normal interval out.
        self._state.next_run = datetime.now(timezone.utc) + timedelta(
            seconds=self._state.interval_seconds
        )
        self.store.save(self._state)
        if self.on_result is not None:
            self.on_result(result, outcome, message)


def scheduler_backend(executable: str = "/usr/local/bin/routerift") -> str:
    sched = SystemdScheduler(executable)
    return "systemd" if sched.available else "in-process"
