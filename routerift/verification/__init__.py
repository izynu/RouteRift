"""Exit-IP verification through the Tor SOCKS proxy.

Every public-IP lookup in RouteRift goes through Tor's SOCKS5 proxy so that
the answer reflects the exit node, never the host's real address. Verifier
results are cached briefly to avoid hammering the check services; a request
for ``fresh=True`` bypasses the cache (used immediately after rotation).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

DEFAULT_SERVICES = [
    "https://check.torproject.org/api/ip",
    "https://api.ipify.org",
    "https://icanhazip.com",
]


class VerificationError(Exception):
    pass


@dataclass
class IpProbe:
    ip: str | None
    source: str | None
    is_tor: bool | None = None
    latency: float = 0.0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.ip is not None


class ExitVerifier:
    def __init__(
        self,
        socks_host: str = "127.0.0.1",
        socks_port: int = 9050,
        services: list[str] | None = None,
        timeout: float = 8.0,
        cache_seconds: int = 20,
    ) -> None:
        self.socks_host = socks_host
        self.socks_port = socks_port
        self.services = services or DEFAULT_SERVICES
        self.timeout = timeout
        self.cache_seconds = cache_seconds
        self._cached: IpProbe | None = None
        self._cached_at: float = 0.0

    @property
    def proxy_url(self) -> str:
        return f"socks5h://{self.socks_host}:{self.socks_port}"

    def _proxies(self) -> dict[str, str]:
        return {"http": self.proxy_url, "https": self.proxy_url}

    def update_port(self, port: int) -> None:
        if port and port != self.socks_port:
            self.socks_port = port
            self._cached = None

    def current_ip(self, fresh: bool = False) -> str | None:
        probe = self.probe(fresh=fresh)
        return probe.ip

    def probe(self, fresh: bool = False) -> IpProbe:
        if not fresh and self._cached is not None:
            if (time.monotonic() - self._cached_at) < self.cache_seconds:
                return self._cached
        probe = self._probe_once()
        if probe.ok:
            self._cached = probe
            self._cached_at = time.monotonic()
        return probe

    def probe_through_tor(self) -> IpProbe:
        """Fresh probe used to force Tor to build a circuit for new traffic."""
        return self.probe(fresh=True)

    def _probe_once(self) -> IpProbe:
        errors: list[str] = []
        for service in self.services:
            start = time.monotonic()
            try:
                resp = requests.get(service, proxies=self._proxies(), timeout=self.timeout)
                resp.raise_for_status()
                ip, is_tor = _extract_ip(service, resp)
            except requests.RequestException as exc:
                errors.append(f"{service}: {type(exc).__name__}")
                continue
            except ValueError as exc:
                errors.append(f"{service}: {exc}")
                continue
            return IpProbe(
                ip=ip,
                source=service,
                is_tor=is_tor,
                latency=time.monotonic() - start,
            )
        return IpProbe(ip=None, source=None, error="; ".join(errors) or "no services configured")

    def verify_is_tor(self) -> bool:
        probe = self.probe(fresh=True)
        return bool(probe.ok and probe.is_tor)


def _extract_ip(service: str, resp: requests.Response) -> tuple[str, bool | None]:
    if "check.torproject.org" in service:
        data = resp.json()
        return str(data.get("IP", "")).strip(), bool(data.get("IsTor"))
    return resp.text.strip(), None
