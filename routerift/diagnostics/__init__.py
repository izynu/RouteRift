"""Health, SOCKS, DNS-leak and IPv6-leak diagnostics with typed results."""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass, field

import requests

from routerift.controller import BootstrapState, TorController, TorError
from routerift.network import dns as dns_mod
from routerift.network import ipv6 as ipv6_mod
from routerift.verification import ExitVerifier

CHECK_TOR_URL = "https://check.torproject.org/api/ip"


class CheckStatus:
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    SKIP = "SKIP"


@dataclass
class Check:
    name: str
    status: str
    message: str
    latency: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status in {CheckStatus.PASS, CheckStatus.SKIP}


@dataclass
class HealthReport:
    checks: list[Check] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return all(c.status != CheckStatus.FAIL for c in self.checks)

    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.status == CheckStatus.FAIL]


def check_process() -> Check:
    from routerift.controller import tor_process_running

    if tor_process_running():
        return Check("Tor process", CheckStatus.PASS, "tor is running")
    return Check("Tor process", CheckStatus.FAIL, "no tor process found")


def check_controlport(controller: TorController) -> Check:
    start = time.monotonic()
    if not controller.is_reachable():
        return Check("ControlPort", CheckStatus.FAIL, f"{controller.host}:{controller.port} closed")
    try:
        controller.connect()
    except TorError as exc:
        return Check("ControlPort", CheckStatus.FAIL, f"auth failed: {exc}")
    return Check("ControlPort", CheckStatus.PASS, "authenticated", time.monotonic() - start)


def check_bootstrap(controller: TorController) -> Check:
    try:
        state: BootstrapState = controller.bootstrap()
    except TorError as exc:
        return Check("Bootstrap", CheckStatus.FAIL, str(exc))
    if state.complete:
        return Check("Bootstrap", CheckStatus.PASS, "100% — circuit-capable")
    return Check("Bootstrap", CheckStatus.WARN, f"{state.progress}% ({state.tag})")


def check_socks(verifier: ExitVerifier) -> Check:
    start = time.monotonic()
    last_error = "no attempt"
    for _ in range(2):
        try:
            resp = requests.get(CHECK_TOR_URL, proxies=verifier._proxies(), timeout=verifier.timeout)
        except requests.RequestException as exc:
            last_error = type(exc).__name__
            continue
        latency = time.monotonic() - start
        try:
            data = resp.json()
        except ValueError:
            return Check("SOCKS5 proxy", CheckStatus.WARN, f"HTTP {resp.status_code}, non-JSON body", latency)
        if data.get("IsTor") is True:
            return Check("SOCKS5 proxy", CheckStatus.PASS, "traffic routed through Tor", latency)
        return Check("SOCKS5 proxy", CheckStatus.FAIL, "connected but NOT through Tor", latency)
    return Check("SOCKS5 proxy", CheckStatus.FAIL, f"SOCKS request failed: {last_error}", time.monotonic() - start)


def check_exit_ip(verifier: ExitVerifier) -> Check:
    probe = verifier.probe(fresh=True)
    if not probe.ok:
        return Check("Exit IP", CheckStatus.FAIL, probe.error or "no exit IP")
    suffix = ""
    if probe.is_tor is True:
        suffix = " (confirmed Tor exit)"
    elif probe.is_tor is False:
        suffix = " (NOT a Tor exit — leak!)"
    status = CheckStatus.FAIL if probe.is_tor is False else CheckStatus.PASS
    return Check("Exit IP", status, f"{probe.ip}{suffix}", probe.latency)


def check_transport(host: str, port: int, name: str) -> Check:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return Check(name, CheckStatus.PASS, f"{host}:{port} listening")
    except OSError:
        return Check(name, CheckStatus.WARN, f"{host}:{port} not listening")


def check_dns_leak(dns_port: int) -> Check:
    probes = dns_mod.probe(domains=["example.com"], dns_port=dns_port)
    leak, message = dns_mod.summarize(probes)
    if leak:
        return Check("DNS leak", CheckStatus.FAIL, message)
    if not any(p.tor_ok for p in probes):
        return Check("DNS leak", CheckStatus.WARN, message)
    return Check("DNS leak", CheckStatus.PASS, message)


def check_ipv6_leak() -> Check:
    probe = ipv6_mod.probe_egress(timeout=2.5)
    leak, message = ipv6_mod.summarize(probe)
    return Check("IPv6 leak", CheckStatus.FAIL if leak else CheckStatus.PASS, message)


def check_firewall(profile_table: str = "routerift") -> Check:
    from routerift.network.firewall import nft_available, table_exists

    if not nft_available():
        return Check("Firewall", CheckStatus.FAIL, "nftables not installed")
    if table_exists(profile_table):
        return Check("Firewall", CheckStatus.PASS, f"table inet {profile_table} active")
    return Check("Firewall", CheckStatus.WARN, "routing inactive (no RouteRift table)")


def health_report(controller: TorController, verifier: ExitVerifier, dns_port: int = 5353) -> HealthReport:
    checks = [
        check_process(),
        check_controlport(controller),
        check_bootstrap(controller),
        check_socks(verifier),
        check_exit_ip(verifier),
        check_transport(verifier.socks_host, verifier.socks_port, "SOCKS port"),
        check_dns_leak(dns_port),
        check_ipv6_leak(),
        check_firewall(),
    ]
    return HealthReport(checks=checks)


def format_report(report: HealthReport) -> str:
    lines = []
    for check in report.checks:
        marker = {"PASS": "✓", "FAIL": "✗", "WARN": "!", "SKIP": "-"}.get(check.status, "?")
        lines.append(f"[{check.status:4}] {marker} {check.name:16} {check.message}")
    return "\n".join(lines)
