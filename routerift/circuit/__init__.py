"""Circuit rotation manager.

Rotation is a four-part operation, and RouteRift only reports success when
*all* parts hold:

  1. Tor accepts SIGNAL NEWNYM (not rate-limited).
  2. A new circuit is actually built after a fresh SOCKS stream nudges Tor.
  3. A fresh outbound request gets a new exit IP.
  4. That IP is reported by an independent verification service.

A NEWNYM request alone proves nothing: Tor rate-limits it, existing streams
keep their old circuits, and a new circuit may coincidentally reuse the same
exit. Every step records its real outcome.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from routerift.controller import (
    Circuit,
    NewnymRateLimited,
    TorController,
    TorError,
    TorUnavailable,
)
from routerift.verification import ExitVerifier


class RotationOutcome(str, Enum):
    SUCCESS = "SUCCESS"
    SAME_EXIT = "SAME_EXIT"
    RATE_LIMITED = "RATE_LIMITED"
    TOR_UNAVAILABLE = "TOR_UNAVAILABLE"
    VERIFY_FAILED = "VERIFY_FAILED"
    NO_NEW_CIRCUIT = "NO_NEW_CIRCUIT"
    ERROR = "ERROR"


@dataclass
class RotationStep:
    label: str
    status: str = "PENDING"  # PENDING | RUNNING | DONE | FAILED
    detail: str = ""

    @property
    def done(self) -> bool:
        return self.status in {"DONE", "FAILED"}


@dataclass
class RotationResult:
    outcome: RotationOutcome
    message: str
    previous_ip: str | None = None
    current_ip: str | None = None
    new_circuit: Circuit | None = None
    elapsed: float = 0.0
    steps: list[RotationStep] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def success(self) -> bool:
        return self.outcome is RotationOutcome.SUCCESS


_STEP_LABELS = [
    "Checking Tor service",
    "Authenticating ControlPort",
    "Requesting NEWNYM",
    "Waiting for new circuit",
    "Verifying exit IP",
]


class RotationBusy(Exception):
    """Another rotation is already in progress."""


class CircuitManager:
    """Serialises rotations and keeps a small history."""

    def __init__(self, controller: TorController, verifier: ExitVerifier, history_size: int = 100) -> None:
        self.controller = controller
        self.verifier = verifier
        self._lock = threading.Lock()
        self._history: list[RotationResult] = []
        self._history_size = history_size
        self.last_result: RotationResult | None = None

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def history(self, count: int = 20) -> list[RotationResult]:
        return list(self._history[-count:])

    def _record(self, result: RotationResult) -> RotationResult:
        self._history.append(result)
        if len(self._history) > self._history_size:
            self._history = self._history[-self._history_size:]
        self.last_result = result
        return result

    def rotate(
        self,
        progress: callable | None = None,
        circuit_timeout: float = 25.0,
        require_new_ip: bool = True,
    ) -> RotationResult:
        """Run a full rotation. ``progress`` receives RotationStep updates."""
        if not self._lock.acquire(blocking=False):
            raise RotationBusy("a rotation is already in progress")
        try:
            return self._rotate_locked(progress or (lambda steps: None), circuit_timeout, require_new_ip)
        finally:
            self._lock.release()

    def _rotate_locked(self, progress: callable, circuit_timeout: float, require_new_ip: bool) -> RotationResult:
        steps = [RotationStep(label=label) for label in _STEP_LABELS]
        result = RotationResult(outcome=RotationOutcome.ERROR, message="", steps=steps)
        start = time.monotonic()

        def emit() -> None:
            progress(list(steps))

        def finish(outcome: RotationOutcome, message: str) -> RotationResult:
            result.outcome = outcome
            result.message = message
            result.elapsed = time.monotonic() - start
            for step in steps:
                if step.status == "RUNNING":
                    step.status = "FAILED" if outcome is not RotationOutcome.SUCCESS else "DONE"
            emit()
            return self._record(result)

        # 1. Tor reachable -------------------------------------------------
        steps[0].status = "RUNNING"; emit()
        if not self.controller.is_reachable():
            steps[0].status = "FAILED"
            steps[0].detail = "ControlPort unreachable"
            return finish(RotationOutcome.TOR_UNAVAILABLE, "Tor ControlPort is unreachable")
        steps[0].status = "DONE"
        steps[0].detail = "ControlPort reachable"

        # 2. Authenticate --------------------------------------------------
        steps[1].status = "RUNNING"; emit()
        try:
            self.controller.connect()
        except (TorUnavailable, TorError) as exc:
            steps[1].status = "FAILED"; steps[1].detail = str(exc)
            return finish(RotationOutcome.TOR_UNAVAILABLE, f"authentication failed: {exc}")
        steps[1].status = "DONE"
        steps[1].detail = "authenticated"

        bootstrap = None
        try:
            bootstrap = self.controller.bootstrap()
        except TorError:
            pass
        if bootstrap is not None and not bootstrap.complete:
            steps[1].status = "FAILED"
            steps[1].detail = f"bootstrap {bootstrap.progress}%"
            return finish(
                RotationOutcome.TOR_UNAVAILABLE,
                f"Tor not fully bootstrapped ({bootstrap.progress}%)",
            )

        # Capture the pre-rotation exit IP through Tor before touching NEWNYM.
        previous_ip = self.verifier.current_ip()
        result.previous_ip = previous_ip

        # 3. NEWNYM --------------------------------------------------------
        steps[2].status = "RUNNING"; emit()
        before_ids = self.controller.circuit_ids()
        try:
            self.controller.request_newnym()
        except NewnymRateLimited as exc:
            steps[2].status = "FAILED"; steps[2].detail = f"retry in {exc.retry_after}s"
            return finish(RotationOutcome.RATE_LIMITED, str(exc))
        except TorError as exc:
            steps[2].status = "FAILED"; steps[2].detail = str(exc)
            return finish(RotationOutcome.ERROR, f"NEWNYM failed: {exc}")
        steps[2].status = "DONE"
        steps[2].detail = "NEWNYM accepted"

        # 4. New circuit ---------------------------------------------------
        steps[3].status = "RUNNING"; emit()
        # NEWNYM only marks circuits dirty; a fresh connection forces a build.
        nudge = self.verifier.probe_through_tor()
        fresh = self.controller.wait_for_new_circuit(before_ids, timeout=circuit_timeout)
        if not fresh:
            steps[3].status = "FAILED"; steps[3].detail = "no BUILT circuit appeared"
            # A new exit IP can still be observed even if we could not attribute
            # it to a specific circuit id; fall through to verification before failing.
        else:
            steps[3].status = "DONE"
            result.new_circuit = fresh[-1]
            steps[3].detail = f"circuit {fresh[-1].circuit_id} via {fresh[-1].exit.short() if fresh[-1].exit else '?'}"

        # 5. Verify exit IP -------------------------------------------------
        steps[4].status = "RUNNING"; emit()
        current_ip = self.verifier.current_ip(fresh=True) or (nudge.ip if nudge else None)
        result.current_ip = current_ip
        if current_ip is None:
            steps[4].status = "FAILED"; steps[4].detail = "verification service unreachable"
            return finish(RotationOutcome.VERIFY_FAILED, "could not verify exit IP through Tor")

        changed = previous_ip is None or current_ip != previous_ip
        steps[4].status = "DONE"
        steps[4].detail = f"exit {current_ip}" + ("" if changed else " (unchanged)")

        if fresh and (changed or not require_new_ip):
            return finish(RotationOutcome.SUCCESS, "circuit rotated and exit verified")
        if not fresh:
            return finish(RotationOutcome.NO_NEW_CIRCUIT, "NEWNYM accepted but no new circuit was built")
        return finish(RotationOutcome.SAME_EXIT, "new circuit built but the exit IP is unchanged")

    def current_exit(self):
        try:
            return self.controller.current_exit()
        except TorError:
            return None

    def circuits(self) -> list[Circuit]:
        try:
            return self.controller.circuits()
        except TorError:
            return []
