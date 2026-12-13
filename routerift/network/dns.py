"""DNS leak detection.

A query is considered non-leaking when it is answered by Tor's DNSPort
(127.0.0.1:5353) *and* the system resolver is either pointed at that same
port or actively refused for external lookups. RouteRift compares answers
from the two paths and reports honestly when they agree (a likely leak) or
when the system path fails (which may also just mean no resolver).

This module never rewrites /etc/resolv.conf. It reports; the user decides.
"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass

TEST_DOMAINS = ["example.com", "cloudflare.com", "wikipedia.org"]


@dataclass
class DnsProbe:
    domain: str
    tor_ok: bool
    system_ok: bool
    tor_answers: list[str]
    system_answers: list[str]
    latency: float = 0.0
    error: str | None = None

    @property
    def leak_suspected(self) -> bool:
        # A leak is only asserted when both paths answered identically; a failed
        # system path is inconclusive (it may be deliberately blocked).
        return bool(
            self.tor_ok
            and self.system_ok
            and self.tor_answers
            and self.tor_answers == self.system_answers
        )


def query_via_dnsport(domain: str, host: str = "127.0.0.1", port: int = 5353, timeout: float = 4.0) -> list[str]:
    """Send a raw DNS A query over UDP to Tor's DNSPort."""
    return _query_raw(domain, host, port, timeout)


def query_via_system(domain: str, timeout: float = 4.0) -> list[str]:
    """Resolve with the system resolver (getaddrinfo)."""
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        infos = socket.getaddrinfo(domain, None, family=socket.AF_INET)
        return sorted({info[4][0] for info in infos})
    except OSError:
        return []
    finally:
        socket.setdefaulttimeout(old)


def _encode_qname(domain: str) -> bytes:
    out = b""
    for label in domain.rstrip(".").split("."):
        encoded = label.encode("idna")
        out += bytes([len(encoded)]) + encoded
    return out + b"\x00"


def _build_query(domain: str, qid: int = 0x5252) -> bytes:
    header = qid.to_bytes(2, "big") + b"\x01\x00" + b"\x00\x01\x00\x00\x00\x00\x00\x00"
    question = _encode_qname(domain) + b"\x00\x01\x00\x01"
    return header + question


def _parse_answers(data: bytes) -> list[str]:
    if len(data) < 12:
        return []
    ancount = int.from_bytes(data[6:8], "big")
    if ancount == 0:
        return []
    # Skip header + question
    idx = 12
    while idx < len(data) and data[idx] != 0:
        idx += data[idx] + 1
    idx += 5  # null label + qtype + qclass
    answers: list[str] = []
    for _ in range(ancount):
        if idx + 12 > len(data):
            break
        # name (compressed pointer or label) — skip safely
        if data[idx] & 0xC0 == 0xC0:
            idx += 2
        else:
            while idx < len(data) and data[idx] != 0:
                idx += data[idx] + 1
            idx += 1
        rtype = int.from_bytes(data[idx : idx + 2], "big")
        _rclass = int.from_bytes(data[idx + 2 : idx + 4], "big")
        _ttl = int.from_bytes(data[idx + 4 : idx + 8], "big")
        rdlen = int.from_bytes(data[idx + 8 : idx + 10], "big")
        idx += 10
        rdata = data[idx : idx + rdlen]
        idx += rdlen
        if rtype == 1 and rdlen == 4:
            answers.append(".".join(str(b) for b in rdata))
    return sorted(set(answers))


def _query_raw(domain: str, host: str, port: int, timeout: float) -> list[str]:
    query = _build_query(domain)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(query, (host, port))
            data, _ = sock.recvfrom(2048)
    except OSError:
        return []
    return _parse_answers(data)


def probe(domains: list[str] | None = None, dns_port: int = 5353) -> list[DnsProbe]:
    results: list[DnsProbe] = []
    for domain in domains or TEST_DOMAINS:
        start = time.monotonic()
        tor_answers = query_via_dnsport(domain, port=dns_port)
        system_answers = query_via_system(domain)
        results.append(
            DnsProbe(
                domain=domain,
                tor_ok=bool(tor_answers),
                system_ok=bool(system_answers),
                tor_answers=tor_answers,
                system_answers=system_answers,
                latency=time.monotonic() - start,
            )
        )
    return results


def summarize(probes: list[DnsProbe]) -> tuple[bool, str]:
    """Return (leak_suspected, human message)."""
    leaked = [p for p in probes if p.leak_suspected]
    if leaked:
        domains = ", ".join(p.domain for p in leaked)
        return True, f"possible DNS leak: system resolver matched Tor answers for {domains}"
    if not any(p.tor_ok for p in probes):
        return False, "inconclusive: Tor DNSPort did not answer (is tor listening on 5353?)"
    return False, "no leak detected: Tor DNSPort answered and system answers diverge or are absent"
