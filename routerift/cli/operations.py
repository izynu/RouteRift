"""Operation runner: executes a menu action without blocking the UI.

Each action receives a :class:`Session` (controller, verifier, managers) and an
``Op`` object for reporting progress. Results are structured so the UI can
render success/failure boxes with the same fields everywhere.

The runner is deliberately backend-agnostic: the TUI calls it through a
worker, and the non-interactive CLI calls it directly, so both paths exercise
the exact same code and produce identical reports.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from routerift import __version__
from routerift.circuit import RotationBusy, RotationOutcome
from routerift.configuration import ConfigError, load, parse_interval, write_defaults
from routerift.diagnostics import (
    CheckStatus,
    health_report,
    format_report,
    check_dns_leak,
    check_firewall,
    check_ipv6_leak,
    check_socks,
    check_exit_ip,
)
from routerift.logging import read_tail
from routerift.network import RoutingError, dns_probe, dns_summary, ipv6_probe, ipv6_summary
from routerift.network.firewall import table_exists
from routerift.scheduler import format_interval, scheduler_backend, validate_interval


@dataclass
class Step:
    label: str
    status: str = "PENDING"  # PENDING | RUNNING | DONE | FAILED
    detail: str = ""


@dataclass
class OpResult:
    title: str
    success: bool
    summary: str
    fields: list[tuple[str, str]] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    elapsed: float = 0.0

    def as_text(self) -> str:
        width = max((len(k) for k, _ in self.fields), default=8) + 2
        out = [self.title, "=" * len(self.title), ""]
        if self.fields:
            for key, value in self.fields:
                out.append(f"  {key:<{width}} : {value}")
            out.append("")
        if self.lines:
            out.extend("  " + line for line in self.lines)
            out.append("")
        out.append(f"  Status  : {'SUCCESS' if self.success else 'FAILED'}")
        out.append(f"  Elapsed : {self.elapsed:.2f}s")
        out.append("")
        out.append(f"  {self.summary}")
        return "\n".join(out)


class Op:
    """Progress handle passed to action handlers."""

    def __init__(self, on_step: Callable[[list[Step]], None] | None = None) -> None:
        self.steps: list[Step] = []
        self._on_step = on_step
        self._start = time.monotonic()

    def step(self, label: str) -> Step:
        step = Step(label=label, status="RUNNING")
        self.steps.append(step)
        self._emit()
        return step

    def done(self, step: Step, detail: str = "") -> None:
        step.status = "DONE"
        step.detail = detail
        self._emit()

    def fail(self, step: Step, detail: str = "") -> None:
        step.status = "FAILED"
        step.detail = detail
        self._emit()

    def _emit(self) -> None:
        if self._on_step is not None:
            self._on_step(list(self.steps))

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._start


class Session:
    """Container for shared runtime state."""

    def __init__(self, settings, controller, verifier, circuit_manager, auto_rotator, store, log_dir) -> None:
        self.settings = settings
        self.controller = controller
        self.verifier = verifier
        self.manager = circuit_manager
        self.rotator = auto_rotator
        self.store = store
        self.log_dir = log_dir
        self.routing = None  # NetworkManager, wired lazily to avoid nft import cost


def build_session(settings=None) -> Session:
    from routerift.circuit import CircuitManager
    from routerift.controller import TorController, detect_cookie_path
    from routerift.scheduler import AutoRotator, ScheduleStore
    from routerift.verification import ExitVerifier

    settings = settings or load()
    controller = TorController(
        settings.tor.control_host,
        settings.tor.control_port,
        cookie_path=detect_cookie_path(settings.tor.data_dir) or settings.tor.cookie_path,
    )
    verifier = ExitVerifier(
        socks_host=settings.tor.socks_host,
        socks_port=settings.tor.socks_port,
        services=settings.app.verify_services,
        timeout=settings.app.request_timeout_seconds,
        cache_seconds=settings.app.exit_ip_cache_seconds,
    )
    manager = CircuitManager(controller, verifier)
    store = ScheduleStore(settings.paths.data_dir / "schedule.json")
    rotator = AutoRotator(manager, store)
    return Session(settings, controller, verifier, manager, rotator, store, settings.paths.log_dir)


# --------------------------------------------------------------------------
# Action handlers
# --------------------------------------------------------------------------

Handler = Callable[[Session, Op, str | None], OpResult]


def _finish(title: str, success: bool, summary: str, op: Op, **kwargs) -> OpResult:
    return OpResult(title=title, success=success, summary=summary, elapsed=op.elapsed, **kwargs)


def act_rotate(session: Session, op: Op, arg: str | None) -> OpResult:
    step = op.step("Rotating circuit")
    try:
        result = session.manager.rotate()
    except RotationBusy:
        op.fail(step, "busy")
        return _finish("CIRCUIT ROTATION", False, "another rotation is already running", op)
    op.done(step, result.outcome.value)
    fields = [
        ("Outcome", result.outcome.value),
        ("Previous IP", result.previous_ip or "unknown"),
        ("Current IP", result.current_ip or "unknown"),
        ("New circuit", result.new_circuit.circuit_id if result.new_circuit else "none built"),
    ]
    if result.new_circuit and result.new_circuit.exit:
        fields.append(("Exit node", result.new_circuit.exit.short()))
    lines = [f"{s.status:4} {s.label}" + (f" — {s.detail}" if s.detail else "") for s in result.steps]
    return _finish(
        "CIRCUIT ROTATION",
        result.success,
        result.message,
        op,
        fields=fields,
        lines=lines,
    )


def act_newnym(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.controller import NewnymRateLimited, TorError

    step = op.step("Requesting NEWNYM")
    try:
        session.controller.request_newnym()
    except NewnymRateLimited as exc:
        op.fail(step, str(exc))
        return _finish(
            "NEWNYM REQUEST",
            False,
            f"rate-limited; retry in ~{exc.retry_after}s (Tor enforces this)",
            op,
        )
    except TorError as exc:
        op.fail(step, str(exc))
        return _finish("NEWNYM REQUEST", False, f"failed: {exc}", op)
    op.done(step, "accepted")
    return _finish(
        "NEWNYM REQUEST",
        True,
        "NEWNYM accepted. Existing streams keep their circuits; new connections will use fresh ones.",
        op,
    )


def act_exit_ip(session: Session, op: Op, arg: str | None) -> OpResult:
    step = op.step("Querying exit IP through Tor")
    probe = session.verifier.probe(fresh=True)
    if not probe.ok:
        op.fail(step, probe.error or "no answer")
        return _finish("EXIT IP", False, f"could not determine exit IP: {probe.error}", op)
    op.done(step, probe.ip or "")
    tor_marker = {True: "yes", False: "NO (leak!)", None: "unconfirmed"}[probe.is_tor]
    return _finish(
        "EXIT IP",
        probe.is_tor is not False,
        f"exit IP {probe.ip} via {probe.source}",
        op,
        fields=[("Exit IP", probe.ip or "?"), ("Is Tor", tor_marker), ("Source", probe.source or "?"), ("Latency", f"{probe.latency*1000:.0f} ms")],
    )


def act_compare(session: Session, op: Op, arg: str | None) -> OpResult:
    current = session.verifier.probe(fresh=True)
    previous = None
    if session.manager.last_result is not None:
        previous = session.manager.last_result.previous_ip
    fields = [
        ("Previous IP", previous or "unknown (no rotation yet)"),
        ("Current IP", current.ip or "unknown"),
    ]
    if previous and current.ip:
        changed = previous != current.ip
        fields.append(("Changed", "yes" if changed else "no"))
        success = True
        summary = "exit IP changed" if changed else "exit IP is unchanged"
    else:
        success = current.ok
        summary = "comparison inconclusive; rotate first to establish a baseline"
    return _finish("EXIT IP COMPARISON", success, summary, op, fields=fields)


def act_circuit_info(session: Session, op: Op, arg: str | None) -> OpResult:
    circuits = session.manager.circuits()
    if not circuits:
        return _finish("CIRCUITS", False, "no built circuits (is Tor running and bootstrapped?)", op)
    lines = [
        f"{c.circuit_id:>4}  {c.status:6}  {c.exit.short() if c.exit else 'no exit'}" for c in circuits
    ]
    return _finish("CIRCUITS", True, f"{len(circuits)} built circuit(s)", op, lines=lines)


def act_tor_status(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.controller import TorError

    step = op.step("Reading Tor status")
    try:
        version = session.controller.version()
        boot = session.controller.bootstrap()
    except TorError as exc:
        op.fail(step, str(exc))
        return _finish("TOR STATUS", False, f"unavailable: {exc}", op)
    op.done(step, "ok")
    fields = [
        ("Version", version),
        ("Bootstrap", f"{boot.progress}% ({boot.tag})"),
        ("Exit", session.controller.current_exit().short() if session.controller.current_exit() else "unknown"),
    ]
    return _finish("TOR STATUS", True, "Tor is reachable", op, fields=fields)


def act_history(session: Session, op: Op, arg: str | None) -> OpResult:
    history = session.manager.history(20)
    if not history:
        return _finish("ROTATION HISTORY", True, "no rotations recorded yet", op)
    lines = []
    for r in reversed(history):
        ts = r.started_at.strftime("%H:%M:%S")
        lines.append(
            f"{ts}  {r.outcome.value:14} {r.previous_ip or '?':>15} -> {r.current_ip or '?':<15} {r.elapsed:5.2f}s"
        )
    return _finish("ROTATION HISTORY", True, f"{len(history)} rotation(s) recorded", op, lines=lines)


def act_health(session: Session, op: Op, arg: str | None) -> OpResult:
    step = op.step("Running health checks")
    report = health_report(session.controller, session.verifier, session.settings.tor.dns_port)
    op.done(step, "complete")
    lines = format_report(report).splitlines()
    failures = report.failures()
    summary = f"{len(report.checks)-len(failures)}/{len(report.checks)} checks passed"
    return _finish("HEALTH CHECK", report.healthy, summary, op, lines=lines)


def act_socks(session: Session, op: Op, arg: str | None) -> OpResult:
    check = check_socks(session.verifier)
    return _finish("SOCKS5 TEST", check.ok, check.message, op,
                   fields=[("Status", check.status), ("Latency", f"{check.latency*1000:.0f} ms")])


def act_dns(session: Session, op: Op, arg: str | None) -> OpResult:
    step = op.step("Probing DNS paths")
    probes = dns_probe(dns_port=session.settings.tor.dns_port)
    leak, message = dns_summary(probes)
    op.done(step, "leak" if leak else "ok")
    lines = [f"{p.domain:20} tor={'yes' if p.tor_ok else 'no ':3} system={'yes' if p.system_ok else 'no'}" for p in probes]
    return _finish("DNS LEAK CHECK", not leak, message, op, lines=lines)


def act_ipv6(session: Session, op: Op, arg: str | None) -> OpResult:
    step = op.step("Testing IPv6 egress")
    probe = ipv6_probe(timeout=2.5)
    leak, message = ipv6_summary(probe)
    op.done(step, "leak" if leak else "blocked")
    return _finish("IPV6 LEAK CHECK", not leak, message, op,
                   fields=[("Reachable", "yes" if probe.reachable else "no"), ("Target", probe.target)])


def act_firewall(session: Session, op: Op, arg: str | None) -> OpResult:
    active = table_exists(session.settings.network.firewall_table)
    rules = ""
    if session.routing is None:
        from routerift.network.routing import NetworkManager, build_profile

        session.routing = NetworkManager(session.controller, session.verifier, build_profile(session.settings), profile_table=session.settings.network.firewall_table)
    if active:
        rules = session.routing.ruleset()
    success = active
    summary = "RouteRift nftables table is active" if active else "no RouteRift table (routing inactive)"
    return _finish("FIREWALL", success, summary, op, lines=rules.splitlines()[:40])


def act_routing_start(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.network.routing import NetworkManager, RoutingError as RE, build_profile

    if session.routing is None:
        session.routing = NetworkManager(session.controller, session.verifier, build_profile(session.settings), profile_table=session.settings.network.firewall_table)
    step = op.step("Enabling system-wide routing")
    try:
        status = session.routing.enable()
    except RE as exc:
        op.fail(step, str(exc))
        return _finish("ROUTING START", False, str(exc), op)
    op.done(step, status.state.value)
    return _finish("ROUTING START", status.state.value == "ACTIVE",
                   f"routing state: {status.state.value}", op,
                   fields=[("State", status.state.value), ("IP forward", str(status.ip_forward)),
                           ("Details", "; ".join(status.details) or "none")])


def act_routing_stop(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.network.routing import NetworkManager, RoutingError as RE, build_profile

    if session.routing is None:
        session.routing = NetworkManager(session.controller, session.verifier, build_profile(session.settings), profile_table=session.settings.network.firewall_table)
    step = op.step("Disabling system-wide routing")
    try:
        status = session.routing.disable()
    except RE as exc:
        op.fail(step, str(exc))
        return _finish("ROUTING STOP", False, str(exc), op)
    op.done(step, status.state.value)
    return _finish("ROUTING STOP", status.state.value == "INACTIVE",
                   f"routing state: {status.state.value}", op)


def act_routing_status(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.network.routing import NetworkManager, build_profile

    if session.routing is None:
        session.routing = NetworkManager(session.controller, session.verifier, build_profile(session.settings), profile_table=session.settings.network.firewall_table)
    status = session.routing.status()
    # A status query succeeds whenever it determined the state; only an
    # assessment error counts as failure. INACTIVE is a valid, healthy answer.
    ok = status.state.value != "ERROR"
    return _finish("ROUTING STATUS", ok,
                   f"state: {status.state.value}", op,
                   fields=[("State", status.state.value), ("Firewall", "active" if status.firewall_active else "inactive"),
                           ("IP forward", str(status.ip_forward)), ("Tor", "connected" if status.tor_reachable else "disconnected")])


def act_tor_restart(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.system import SystemError_, restart_service

    step = op.step("Restarting Tor service")
    try:
        ok = restart_service(session.settings.tor.service_name)
    except SystemError_ as exc:
        op.fail(step, str(exc))
        return _finish("TOR RESTART", False, str(exc), op)
    op.done(step, "ok" if ok else "failed")
    return _finish("TOR RESTART", ok, "Tor service restarted" if ok else "restart failed", op)


def act_verify_connectivity(session: Session, op: Op, arg: str | None) -> OpResult:
    check = check_socks(session.verifier)
    return _finish("TOR CONNECTIVITY", check.ok, check.message, op)


def _interval_resolver(session: Session, arg: str | None, op: Op) -> int | None:
    if arg:
        try:
            return parse_interval(arg)
        except ConfigError as exc:
            return None
    return session.rotator.state.interval_seconds


def act_auto_enable(session: Session, op: Op, arg: str | None) -> OpResult:
    session.rotator.enable()
    backend = scheduler_backend()
    return _finish(
        "AUTO ROTATION",
        True,
        f"enabled every {format_interval(session.rotator.state.interval_seconds)} ({backend} backend)",
        op,
    )


def act_auto_disable(session: Session, op: Op, arg: str | None) -> OpResult:
    session.rotator.disable()
    return _finish("AUTO ROTATION", True, "automatic rotation disabled", op)


def act_auto_interval(session: Session, op: Op, arg: str | None) -> OpResult:
    if not arg:
        current = session.rotator.state.interval_seconds
        return _finish("ROTATION INTERVAL", True, f"current interval is {format_interval(current)}", op)
    try:
        seconds = validate_interval(parse_interval(arg))
    except ConfigError as exc:
        return _finish("ROTATION INTERVAL", False, str(exc), op)
    session.rotator.configure(seconds)
    return _finish("ROTATION INTERVAL", True, f"interval set to {format_interval(seconds)}", op)


def act_auto_schedule(session: Session, op: Op, arg: str | None) -> OpResult:
    st = session.rotator.state
    fields = [
        ("Enabled", "yes" if st.enabled else "no"),
        ("Interval", format_interval(st.interval_seconds)),
        ("Last run", st.last_run.strftime("%Y-%m-%d %H:%M:%S") if st.last_run else "never"),
        ("Last outcome", st.last_outcome or "—"),
        ("Next run", st.next_run.strftime("%Y-%m-%d %H:%M:%S") if st.next_run else "—"),
    ]
    return _finish("SCHEDULE", True, "current automatic rotation schedule", op, fields=fields)


def act_config_version(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift import __app_name__, __tagline__

    return _finish(
        "VERSION",
        True,
        f"{__app_name__} {__version__} — {__tagline__}",
        op,
        fields=[("Version", __version__), ("Python", __import__("sys").version.split()[0])],
    )


def act_config_tor(session: Session, op: Op, arg: str | None) -> OpResult:
    t = session.settings.tor
    fields = [
        ("ControlPort", f"{t.control_host}:{t.control_port}"),
        ("SOCKS", f"{t.socks_host}:{t.socks_port}"),
        ("TransPort", str(t.trans_port)),
        ("DNSPort", str(t.dns_port)),
        ("Cookie", t.cookie_path),
        ("Drop-in", t.torrc_dropin),
    ]
    return _finish("TOR CONFIGURATION", True, "effective Tor settings", op, fields=fields)


def act_config_network(session: Session, op: Op, arg: str | None) -> OpResult:
    n = session.settings.network
    fields = [
        ("IPv6 mode", n.ipv6_mode),
        ("Kill switch", "on" if n.kill_switch else "off"),
        ("DNS protection", "on" if n.dns_leak_protection else "off"),
        ("Table", n.firewall_table),
        ("Excluded", ", ".join(n.exclude_subnets) or "none"),
    ]
    return _finish("NETWORK CONFIGURATION", True, "effective network settings", op, fields=fields)


def act_config_defaults(session: Session, op: Op, arg: str | None) -> OpResult:
    written = write_defaults(session.settings.paths)
    return _finish(
        "DEFAULTS",
        True,
        f"wrote {len(written)} default file(s); existing files were preserved",
        op,
        lines=[str(p) for p in written],
    )


def act_logs_app(session: Session, op: Op, arg: str | None) -> OpResult:
    lines = read_tail(session.log_dir / "routerift.log", max_lines=80)
    if not lines:
        return _finish("APP LOGS", True, "no application log entries yet", op)
    return _finish("APP LOGS", True, f"{len(lines)} recent line(s)", op, lines=lines)


def act_logs_tor(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.system import journal_tail

    lines = journal_tail(session.settings.tor.service_name, 80)
    if not lines:
        return _finish("TOR LOGS", True, "journal returned no Tor entries (or journalctl unavailable)", op)
    return _finish("TOR LOGS", True, f"{len(lines)} recent line(s)", op, lines=lines)


def act_logs_export(session: Session, op: Op, arg: str | None) -> OpResult:
    import json

    out_dir = session.settings.paths.log_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "diagnostics-export.json"
    report = health_report(session.controller, session.verifier, session.settings.tor.dns_port)
    payload = {
        "version": __version__,
        "generated": datetime.now(timezone.utc).isoformat(),
        "checks": [{"name": c.name, "status": c.status, "message": c.message, "latency": c.latency} for c in report.checks],
        "rotation_history": [
            {"outcome": r.outcome.value, "previous_ip": r.previous_ip, "current_ip": r.current_ip, "elapsed": r.elapsed}
            for r in session.manager.history(50)
        ],
    }
    target.write_text(json.dumps(payload, indent=2))
    try:
        import os

        os.chmod(target, 0o600)
    except OSError:
        pass
    return _finish("EXPORT DIAGNOSTICS", True, f"wrote {target}", op, lines=[str(target)])


def act_logs_clear(session: Session, op: Op, arg: str | None) -> OpResult:
    log = session.log_dir / "routerift.log"
    if log.exists():
        log.write_text("")
        return _finish("CLEAR LOGS", True, f"truncated {log}", op)
    return _finish("CLEAR LOGS", True, "no log file to clear", op)


def act_auto_start(session: Session, op: Op, arg: str | None) -> OpResult:
    """Start the scheduler process; enable() is what starts the backend thread."""
    session.rotator.enable()
    backend = scheduler_backend()
    return _finish(
        "SCHEDULER START",
        True,
        f"scheduler running ({backend} backend), interval {format_interval(session.rotator.state.interval_seconds)}",
        op,
    )


def act_auto_stop(session: Session, op: Op, arg: str | None) -> OpResult:
    session.rotator.disable()
    return _finish("SCHEDULER STOP", True, "scheduler stopped; automatic rotation disabled", op)


def act_config_startup(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.system import service_enabled

    try:
        enabled = service_enabled("routerift-rotate.timer")
    except Exception:
        enabled = None
    fields = [
        ("Tor service", session.settings.tor.service_name),
        ("Auto-rotation", "enabled" if session.rotator.state.enabled else "disabled"),
        ("Timer unit", "enabled" if enabled else ("unknown" if enabled is None else "disabled")),
    ]
    return _finish("STARTUP BEHAVIOUR", True, "startup behaviour summary", op, fields=fields)


def act_config_logging(session: Session, op: Op, arg: str | None) -> OpResult:
    fields = [
        ("Log level", session.settings.app.log_level),
        ("Directory", str(session.log_dir)),
        ("History size", str(session.settings.app.history_size)),
    ]
    return _finish("LOGGING", True, "effective logging settings", op, fields=fields)


def act_logs_install(session: Session, op: Op, arg: str | None) -> OpResult:
    from routerift.logging import read_tail

    lines = read_tail(session.settings.paths.backup_dir.parent / "log" / "install.log", max_lines=80)
    if not lines:
        # Fall back to the manifest if present
        from routerift.system import Manifest

        manifest = Manifest.load(session.settings.paths.data_dir / "manifest.txt")
        if manifest.files:
            return _finish(
                "INSTALLATION HISTORY",
                True,
                f"{len(manifest.files)} file(s) tracked in the installation manifest",
                op,
                lines=manifest.files[:60],
            )
        return _finish("INSTALLATION HISTORY", True, "no installation history found", op)
    return _finish("INSTALLATION HISTORY", True, f"{len(lines)} line(s)", op, lines=lines)


ACTIONS: dict[str, Handler] = {
    "circuit:rotate": act_rotate,
    "circuit:newnym": act_newnym,
    "circuit:exit-ip": act_exit_ip,
    "circuit:compare": act_compare,
    "circuit:info": act_circuit_info,
    "circuit:status": act_tor_status,
    "circuit:history": act_history,
    "diag:health": act_health,
    "diag:socks": act_socks,
    "diag:dns": act_dns,
    "diag:ipv6": act_ipv6,
    "diag:ip": act_exit_ip,
    "diag:firewall": act_firewall,
    "diag:complete": act_health,
    "routing:start": act_routing_start,
    "routing:stop": act_routing_stop,
    "conn:status": act_routing_status,
    "conn:routing": act_routing_status,
    "routing:restore": act_routing_stop,
    "conn:verify": act_verify_connectivity,
    "tor:restart": act_tor_restart,
    "auto:enable": act_auto_enable,
    "auto:disable": act_auto_disable,
    "auto:start": act_auto_start,
    "auto:stop": act_auto_stop,
    "auto:interval": act_auto_interval,
    "auto:schedule": act_auto_schedule,
    "config:tor": act_config_tor,
    "config:network": act_config_network,
    "config:version": act_config_version,
    "config:defaults": act_config_defaults,
    "config:startup": act_config_startup,
    "config:logging": act_config_logging,
    "logs:app": act_logs_app,
    "logs:tor": act_logs_tor,
    "logs:install": act_logs_install,
    "logs:export": act_logs_export,
    "logs:clear": act_logs_clear,
}


def run_action(action: str, session: Session, arg: str | None = None, on_step=None) -> OpResult:
    handler = ACTIONS.get(action)
    op = Op(on_step=on_step)
    if handler is None:
        return OpResult(title="UNKNOWN ACTION", success=False, summary=f"no handler for {action}", elapsed=op.elapsed)
    try:
        return handler(session, op, arg)
    except Exception as exc:  # surfaced, never swallowed
        return OpResult(
            title="ERROR",
            success=False,
            summary=f"{type(exc).__name__}: {exc}",
            elapsed=op.elapsed,
        )
