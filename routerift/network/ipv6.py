"""IPv6 leak assessment.

Tor refuses IPv6 transport, so any successful IPv6 egress from the host is a
leak. RouteRift measures rather than assumes: it attempts a direct IPv6 TCP
connection to a well-known address and reports whether the kernel allowed it.

Disabling IPv6 is opt-in and reversible; the module snapshots the sysctls it
changes so ``uninstall`` can put them back.
"""

from __future__ import annotations

import socket
import subprocess
from dataclasses import dataclass

IPV6_TARGETS = [
    ("2606:4700:4700::1111", 443),  # Cloudflare
    ("2001:4860:4860::8888", 443),  # Google DNS
]

IPV6_SYSCTLS = [
    "net.ipv6.conf.all.disable_ipv6",
    "net.ipv6.conf.default.disable_ipv6",
]


@dataclass
class Ipv6Probe:
    reachable: bool
    target: str
    latency: float
    error: str | None = None

    @property
    def leaks(self) -> bool:
        return self.reachable


def _read_sysctl(key: str) -> int | None:
    try:
        out = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, timeout=4)
        if out.returncode == 0:
            return int(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def ipv6_disabled() -> bool:
    values = [_read_sysctl(k) for k in IPV6_SYSCTLS]
    return all(v == 1 for v in values if v is not None)


def has_global_ipv6_address() -> bool:
    try:
        out = subprocess.run(["ip", "-6", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=4)
        return "inet6" in out.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def probe_egress(timeout: float = 3.0) -> Ipv6Probe:
    import time

    start = time.monotonic()
    for address, port in IPV6_TARGETS:
        try:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect((address, port))
            return Ipv6Probe(True, address, time.monotonic() - start)
        except OSError as exc:
            last = str(exc)
    return Ipv6Probe(False, IPV6_TARGETS[0][0], time.monotonic() - start, last)


def summarize(probe: Ipv6Probe) -> tuple[bool, str]:
    if probe.reachable:
        return True, f"IPv6 leak: host reached {probe.target} directly over IPv6"
    if ipv6_disabled():
        return False, "no IPv6 leak: IPv6 is disabled at the kernel level"
    return False, "no IPv6 leak: direct IPv6 egress was refused or timed out"


def snapshot() -> dict[str, int | None]:
    return {key: _read_sysctl(key) for key in IPV6_SYSCTLS}


def disable(previous: dict[str, int | None] | None = None) -> dict[str, int | None]:
    state = previous if previous is not None else snapshot()
    for key in IPV6_SYSCTLS:
        subprocess.run(["sysctl", "-w", f"{key}=1"], capture_output=True, text=True, timeout=4)
    return state


def restore(state: dict[str, int | None]) -> None:
    for key, value in state.items():
        if value is not None:
            subprocess.run(["sysctl", "-w", f"{key}={value}"], capture_output=True, text=True, timeout=4)
