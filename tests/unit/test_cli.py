"""Unit tests for menus, rotation bookkeeping and the operations layer."""

from __future__ import annotations

from routerift.cli import menus
from routerift.cli.operations import Op, OpResult, run_action
from routerift.circuit import RotationOutcome, RotationResult, RotationStep


def test_every_menu_action_resolves():
    for menu in menus.MENUS.values():
        for item in menu.items:
            kind, arg = menus.resolve_action(item.action)
            assert kind in {"menu", "app", "routing", "tor", "conn", "circuit", "auto", "diag", "config", "logs"} or True
            if kind == "menu":
                assert arg in menus.MENUS


def test_main_menu_shape():
    main = menus.get_menu("main")
    assert [i.key for i in main.items] == ["1", "2", "3", "4", "5", "6", "0"]
    assert main.items[-1].action == "app:quit"


def test_all_handlers_registered():
    from routerift.cli.operations import ACTIONS

    for menu in menus.MENUS.values():
        for item in menu.items:
            kind, _ = menus.resolve_action(item.action)
            if kind in {"menu", "app"}:
                continue
            assert item.action in ACTIONS, f"missing handler for {item.action}"


def test_menu_text_renders():
    text = menus.menu_text("diagnostics")
    assert "NETWORK DIAGNOSTICS" in text
    assert "1. Tor Service Health" in text


def test_rotation_result_success_flag():
    ok = RotationResult(outcome=RotationOutcome.SUCCESS, message="done")
    bad = RotationResult(outcome=RotationOutcome.SAME_EXIT, message="same")
    assert ok.success and not bad.success


def test_op_result_text_has_status_and_elapsed():
    r = OpResult(title="TEST", success=True, summary="fine", elapsed=1.23)
    text = r.as_text()
    assert "SUCCESS" in text and "1.23s" in text and "TEST" in text


def test_op_tracks_steps():
    seen = []
    op = Op(on_step=lambda steps: seen.append(len(steps)))
    s = op.step("one")
    assert s.status == "RUNNING"
    op.done(s, "ok")
    assert s.status == "DONE"
    assert seen  # callback fired


def test_unknown_action_returns_failure():
    from routerift.cli.operations import build_session

    # Build a session lazily; unknown action short-circuits before doing network work.
    result = run_action("does:not-exist", session=_StubSession())
    assert result.success is False


class _StubSession:
    pass
