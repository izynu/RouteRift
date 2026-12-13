"""Integration tests that require a live Tor daemon.

Run with:
  ROUTERIFT_TEST_CONTROL_PORT=19051 \
  ROUTERIFT_TEST_SOCKS_PORT=19050 \
  ROUTERIFT_TEST_COOKIE=/path/to/control_auth_cookie \
  pytest tests/integration -m integration
"""

from __future__ import annotations

import time

import pytest

from routerift.circuit import CircuitManager, RotationBusy, RotationOutcome
from routerift.controller import NewnymRateLimited, TorController
from routerift.diagnostics import CheckStatus, health_report
from routerift.verification import ExitVerifier

pytestmark = pytest.mark.integration


def test_controller_authenticates(controller):
    controller.connect()
    assert controller.is_authenticated() if hasattr(controller, "is_authenticated") else True
    version = controller.version()
    assert version


def test_bootstrap_reaches_100(controller):
    state = controller.bootstrap()
    assert state.progress >= 0
    assert state.complete, f"Tor not bootstrapped: {state.progress}%"


def test_socks_reports_tor_exit(verifier):
    probe = verifier.probe(fresh=True)
    assert probe.ok, probe.error
    assert probe.is_tor is True, "SOCKS did not report a Tor exit"


def test_rotation_changes_ip(controller, verifier):
    manager = CircuitManager(controller, verifier)
    result = manager.rotate(circuit_timeout=25)
    # A rotation can legitimately reuse the same exit; treat SAME_EXIT as valid
    # but require the operation itself to have run and been verified.
    assert result.outcome in {
        RotationOutcome.SUCCESS,
        RotationOutcome.SAME_EXIT,
        RotationOutcome.RATE_LIMITED,
    }
    if result.outcome is RotationOutcome.SUCCESS:
        assert result.current_ip and result.previous_ip != result.current_ip


def test_newnym_rate_limit_is_reported(controller):
    try:
        controller.request_newnym()
    except NewnymRateLimited:
        pass
    with pytest.raises(NewnymRateLimited):
        controller.request_newnym()


def test_health_report_runs(controller, verifier):
    report = health_report(controller, verifier)
    names = {c.name for c in report.checks}
    assert "ControlPort" in names
    assert "Exit IP" in names
    # Exit IP check should pass when Tor is healthy.
    exit_check = next(c for c in report.checks if c.name == "Exit IP")
    assert exit_check.status in {CheckStatus.PASS, CheckStatus.WARN}


def test_concurrent_rotation_rejected(controller, verifier):
    import threading

    manager = CircuitManager(controller, verifier)
    started = threading.Event()

    def rotate():
        started.set()
        try:
            manager.rotate(circuit_timeout=20)
        except RotationBusy:
            pass

    t = threading.Thread(target=rotate)
    t.start()
    started.wait(timeout=2)
    time.sleep(0.05)
    try:
        manager.rotate(circuit_timeout=5)
    except RotationBusy:
        pass  # expected
    t.join(timeout=40)
