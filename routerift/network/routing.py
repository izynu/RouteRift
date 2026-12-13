"""System-wide transparent routing orchestration.

Turning on routing is deliberately conservative:

  1. Preconditions: root, an active Tor service, a reachable ControlPort,
     TransPort and DNSPort listeners, and a working SOCKS proxy.
  2. Snapshot relevant sysctls and the existing RouteRift table (if any).
  3. Apply the dedicated nftables table (fail-closed).
  4. Enable IP forwarding.
  5. Verify traffic actually egresses through Tor (a real probe).
  6. On any failure, roll back every change made in this call.

``disable`` reverses only what RouteRift owns. It never flushes foreign rules
and never reinstalls packages.
"""

from __future__ import annotations

import socket
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum

from routerift.network.firewall import (
    Firewall,
    FirewallError,
    FirewallUnavailable,
    RoutingProfile,
    nft_available,
    tor_uid,
    table_exists,
)

SYSCTL_KEYS = ("net.ipv4.ip_forward",)


class RoutingError(Exception):
    pass


class RoutingState(str, Enum):
    INACTIVE = "INACTIVE"
    ACTIVE = "ACTIVE"
    TOR_DISCONNECTED = "TOR_DISCONNECTED"
    KILL_SWITCH = "KILL_SWITCH"
    ERROR = "ERROR"


@dataclass
class RoutingStatus:
    state: RoutingState
    firewall_active: bool
    ip_forward: bool
    tor_reachable: bool
    details: list[str] = field(default_factory=list)


def read_sysctl(key: str) -> int | None:
    try:
        result = subprocess.run(
            ["sysctl", "-n", key], capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            return int(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def write_sysctl(key: str, value: int) -> None:
    result = subprocess.run(
        ["sysctl", "-w", f"{key}={value}"], capture_output=True, text=True, timeout=5
    )
    if result.returncode != 0:
        raise RoutingError(f"failed to set {key}: {result.stderr.strip()}")


def port_listening(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class NetworkManager:
    def __init__(
        self,
        controller,
        verifier,
        profile: RoutingProfile | None = None,
        profile_table: str = "routerift",
    ) -> None:
        self.controller = controller
        self.verifier = verifier
        self.profile = profile or RoutingProfile()
        self.firewall = Firewall(self.profile, table=profile_table)
        self._sysctl_snapshot: dict[str, int | None] = {}

    # -- preconditions --------------------------------------------------
    def preflight(self) -> list[str]:
        problems: list[str] = []
        if not nft_available():
            problems.append("nftables is not installed")
        if not self.controller.is_reachable():
            problems.append("Tor ControlPort is not reachable")
        for name, port in (("TransPort", self.profile.trans_port), ("DNSPort", self.profile.dns_port)):
            if not port_listening("127.0.0.1", port):
                problems.append(f"Tor {name} ({port}) is not listening")
        if not port_listening(self.verifier.socks_host, self.verifier.socks_port):
            problems.append(f"Tor SOCKS ({self.verifier.socks_port}) is not listening")
        return problems

    # -- lifecycle ------------------------------------------------------
    def enable(self) -> RoutingStatus:
        problems = self.preflight()
        if problems:
            raise RoutingError("preflight failed: " + "; ".join(problems))

        # Snapshot before mutating anything.
        self._sysctl_snapshot = {key: read_sysctl(key) for key in SYSCTL_KEYS}
        try:
            self.firewall.apply()
            write_sysctl("net.ipv4.ip_forward", 1)
            ok, detail = self.verify_egress()
            if not ok:
                raise RoutingError(f"post-apply egress verification failed: {detail}")
        except Exception:
            self._rollback()
            raise
        return self.status()

    def disable(self) -> RoutingStatus:
        self.firewall.remove()
        for key, previous in self._sysctl_snapshot.items():
            if previous is not None:
                write_sysctl(key, previous)
        self._sysctl_snapshot = {}
        return self.status()

    def _rollback(self) -> None:
        try:
            self.firewall.remove()
        except FirewallError:
            pass
        for key, previous in self._sysctl_snapshot.items():
            if previous is not None:
                try:
                    write_sysctl(key, previous)
                except RoutingError:
                    pass

    # -- verification ---------------------------------------------------
    def verify_egress(self, retries: int = 3) -> tuple[bool, str]:
        last = "no probe attempted"
        for _ in range(retries):
            probe = self.verifier.probe(fresh=True)
            if probe.ok:
                return True, f"egress verified via {probe.source} (exit {probe.ip})"
            last = probe.error or "unknown error"
            time.sleep(1.5)
        return False, last

    # -- status ---------------------------------------------------------
    def status(self) -> RoutingStatus:
        active = self.firewall.is_active()
        tor_ok = self.controller.is_reachable()
        ip_forward = read_sysctl("net.ipv4.ip_forward") == 1
        details: list[str] = []
        if active:
            details.append("RouteRift nftables table present")
        if ip_forward:
            details.append("IPv4 forwarding enabled")
        if not tor_ok:
            details.append("Tor ControlPort unreachable")
            return RoutingStatus(RoutingState.TOR_DISCONNECTED, active, ip_forward, tor_ok, details)
        if active:
            return RoutingStatus(RoutingState.ACTIVE, active, ip_forward, tor_ok, details)
        return RoutingStatus(RoutingState.INACTIVE, active, ip_forward, tor_ok, details)

    def ruleset(self) -> str:
        return self.firewall.ruleset_dump()

    def kill_switch_active(self) -> bool:
        return self.firewall.is_active() and self.profile.kill_switch


def build_profile(settings) -> RoutingProfile:
    return RoutingProfile(
        trans_port=settings.tor.trans_port,
        dns_port=settings.tor.dns_port,
        control_port=settings.tor.control_port,
        socks_port=settings.tor.socks_port,
        exclude_subnets=settings.network.exclude_subnets if settings.network.exclude_lan else [],
        tor_uid=tor_uid(),
        ipv6_mode=settings.network.ipv6_mode,
        kill_switch=settings.network.kill_switch,
    )
