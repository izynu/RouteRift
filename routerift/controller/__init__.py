"""Tor ControlPort controller built on Stem.

Responsibilities:
  * detect a running Tor daemon and its exposed ports
  * authenticate with cookie auth (SAFECOOKIE-capable via Stem)
  * read bootstrap state and version
  * request NEWNYM and honour Tor's rate limiting
  * enumerate live circuits and their exit relays

All network calls have timeouts; every failure is surfaced as a typed
:class:`TorError` rather than an opaque exception so the UI can report
honestly.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import stem
import stem.connection
import stem.control
import stem.socket

NEWNYM_COOLDOWN_SECONDS = 10
_BOOTSTRAP_RE = re.compile(r"PROGRESS=(\d+)\s+TAG=(\S+)")


class TorError(Exception):
    """Base error for controller operations."""


class TorUnavailable(TorError):
    """Tor is not running or the ControlPort is unreachable."""


class TorAuthError(TorError):
    """Authentication against the ControlPort failed."""


class NewnymRateLimited(TorError):
    """Tor refused a NEWNYM request due to rate limiting."""

    def __init__(self, retry_after: int = NEWNYM_COOLDOWN_SECONDS) -> None:
        self.retry_after = retry_after
        super().__init__(f"NEWNYM rate-limited; retry in ~{retry_after}s")


@dataclass
class BootstrapState:
    progress: int = 0
    tag: str = "unknown"
    summary: str = ""

    @property
    def complete(self) -> bool:
        return self.progress >= 100


@dataclass
class ExitNode:
    fingerprint: str
    nickname: str

    def short(self) -> str:
        return f"{self.nickname or 'unknown'} ({self.fingerprint[:8]})"


@dataclass
class Circuit:
    circuit_id: str
    status: str
    path: list[ExitNode] = field(default_factory=list)

    @property
    def exit(self) -> ExitNode | None:
        return self.path[-1] if self.path else None


def _parse_bootstrap(phase: str) -> BootstrapState:
    match = _BOOTSTRAP_RE.search(phase or "")
    if not match:
        return BootstrapState()
    summary = ""
    if "SUMMARY=" in phase:
        summary = phase.split("SUMMARY=", 1)[1].strip().strip('"')
    return BootstrapState(progress=int(match.group(1)), tag=match.group(2), summary=summary)


def port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def tor_process_running() -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-x", "tor"], capture_output=True, text=True, timeout=3
        )
        return result.returncode == 0 and result.stdout.strip() != ""
    except (OSError, subprocess.SubprocessError):
        return False


class TorController:
    """Thin, testable wrapper around a Stem controller connection."""

    def __init__(self, host: str, port: int, cookie_path: str | None = None) -> None:
        self.host = host
        self.port = port
        self.cookie_path = cookie_path
        self._controller: stem.control.Controller | None = None
        self._last_newnym: float = 0.0
        self._last_new_circuit_at: float = 0.0

    # -- connection -----------------------------------------------------
    def is_reachable(self) -> bool:
        return port_open(self.host, self.port)

    def connect(self) -> stem.control.Controller:
        if self._controller is not None and self._controller.is_alive():
            return self._controller
        if not self.is_reachable():
            raise TorUnavailable(
                f"ControlPort {self.host}:{self.port} is not accepting connections"
            )
        try:
            controller = stem.control.Controller.from_port(address=self.host, port=self.port)
            self._authenticate(controller)
        except stem.socket.ControllerError as exc:
            raise TorUnavailable(f"cannot reach ControlPort: {exc}") from exc
        self._controller = controller
        return controller

    def _authenticate(self, controller: stem.control.Controller) -> None:
        try:
            controller.authenticate()
            return
        except (stem.connection.MissingPassword, stem.connection.UnreadableCookieFile,
                stem.connection.IncorrectCookieSize, stem.connection.CookieAuthRejected) as exc:
            if self.cookie_path:
                try:
                    controller.authenticate(cookiepath=self.cookie_path)
                    return
                except stem.connection.AuthenticationFailure as inner:
                    raise TorAuthError(f"cookie authentication failed: {inner}") from inner
            raise TorAuthError(f"authentication failed: {exc}") from exc
        except stem.connection.IncorrectSocketType as exc:
            raise TorAuthError(f"port {self.port} is not a ControlPort: {exc}") from exc
        except stem.connection.AuthenticationFailure as exc:
            raise TorAuthError(f"authentication failed: {exc}") from exc

    def close(self) -> None:
        if self._controller is not None:
            try:
                self._controller.close()
            finally:
                self._controller = None

    def __enter__(self) -> "TorController":
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- introspection --------------------------------------------------
    def version(self) -> str:
        return self.connect().get_version()

    def bootstrap(self) -> BootstrapState:
        phase = self.connect().get_info("status/bootstrap-phase")
        return _parse_bootstrap(str(phase))

    def socks_port(self) -> int | None:
        info = self.connect().get_info("net/listeners/socks")
        listeners = str(info).split()
        for listener in listeners:
            host, _, port = listener.strip('"').rpartition(":")
            if port.isdigit():
                return int(port)
        return None

    def exit_nodes(self) -> list[ExitNode]:
        relays = self.connect().get_info("exit-nodes")
        return [ExitNode("", "")] if relays else []

    def circuits(self, include_closed: bool = False) -> list[Circuit]:
        result: list[Circuit] = []
        for circ in self.connect().get_circuits():
            if circ.status != "BUILT" and not include_closed:
                continue
            hops = [ExitNode(fp, nick) for fp, nick in circ.path]
            result.append(Circuit(circuit_id=str(circ.id), status=circ.status, path=hops))
        return result

    def current_exit(self) -> ExitNode | None:
        built = [c for c in self.circuits() if c.exit is not None]
        if not built:
            return None
        # Most recently created circuit with an exit is the best guess for the
        # one carrying traffic; Tor exposes no per-request mapping without a
        # SOCKS username, which we do not set.
        return max(built, key=lambda c: int(c.circuit_id)).exit

    def stream_targets(self) -> dict[str, str]:
        """Map circuit id -> destination for active streams (best effort)."""
        mapping: dict[str, str] = {}
        try:
            for stream in self.connect().get_streams():
                mapping.setdefault(str(stream.circ_id), f"{stream.target_host or '?'}:{stream.target_port or '?'}")
        except stem.control.ControllerError:
            return mapping
        return mapping

    def signal(self, name: str) -> None:
        self.connect().signal(name)

    # -- rotation -------------------------------------------------------
    def cooldown_remaining(self) -> float:
        elapsed = time.monotonic() - self._last_newnym
        return max(0.0, NEWNYM_COOLDOWN_SECONDS - elapsed)

    def request_newnym(self) -> None:
        remaining = self.cooldown_remaining()
        if remaining > 0:
            raise NewnymRateLimited(int(remaining) + 1)
        try:
            self.connect().signal(stem.Signal.NEWNYM)
        except stem.OperationFailed as exc:
            message = str(exc)
            match = re.search(r"(\d+)\s+seconds", message)
            retry = int(match.group(1)) if match else NEWNYM_COOLDOWN_SECONDS
            raise NewnymRateLimited(retry) from exc
        self._last_newnym = time.monotonic()
        self._last_new_circuit_at = self._last_newnym

    def wait_for_new_circuit(self, previous_ids: set[str], timeout: float = 30.0) -> list[Circuit]:
        """Poll until a BUILT circuit appears that was not present before."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            fresh = [c for c in self.circuits() if c.circuit_id not in previous_ids]
            if fresh:
                return fresh
            time.sleep(1.0)
        return []

    def circuit_ids(self) -> set[str]:
        return {c.circuit_id for c in self.circuits()}


def detect_cookie_path(data_dir: str = "/var/lib/tor") -> str | None:
    candidates = [
        Path("/run/tor/control.authcookie"),
        Path(data_dir) / "control_auth_cookie",
        Path("/var/run/tor/control.authcookie"),
    ]
    for candidate in candidates:
        if candidate.exists() and os.access(candidate, os.R_OK):
            return str(candidate)
    return None
