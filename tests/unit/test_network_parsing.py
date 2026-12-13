"""Unit tests for DNS parsing, IPv6 summarisation and verification helpers."""

from __future__ import annotations

from routerift.network import dns as dns_mod
from routerift.network import ipv6 as ipv6_mod
from routerift.verification import ExitVerifier, IpProbe, _extract_ip


def _build_response(ip: str) -> bytes:
    import struct

    q = dns_mod._build_query("example.com")
    header = q[:12]
    # set answer count = 1
    header = header[:6] + (1).to_bytes(2, "big") + header[8:]
    question = q[12:]
    answer = (
        b"\xc0\x0c"  # pointer to name
        + struct.pack(">HHIH", 1, 1, 60, 4)
        + bytes(int(x) for x in ip.split("."))
    )
    return header + question + answer


def test_parse_answers_extracts_ipv4():
    data = _build_response("93.184.216.34")
    assert dns_mod._parse_answers(data) == ["93.184.216.34"]


def test_parse_answers_empty():
    assert dns_mod._parse_answers(b"") == []
    assert dns_mod._parse_answers(b"\x00" * 12) == []


def test_dns_summary_flags_leak_when_identical():
    probes = [
        dns_mod.DnsProbe("a.com", True, True, ["1.2.3.4"], ["1.2.3.4"]),
    ]
    leak, msg = dns_mod.summarize(probes)
    assert leak and "leak" in msg.lower()


def test_dns_summary_no_leak_when_divergent():
    probes = [dns_mod.DnsProbe("a.com", True, True, ["1.2.3.4"], ["5.6.7.8"])]
    leak, _ = dns_mod.summarize(probes)
    assert not leak


def test_dns_summary_inconclusive_without_tor():
    probes = [dns_mod.DnsProbe("a.com", False, True, [], ["1.2.3.4"])]
    leak, msg = dns_mod.summarize(probes)
    assert not leak and "inconclusive" in msg


def test_ipv6_summary_leak():
    probe = ipv6_mod.Ipv6Probe(reachable=True, target="x", latency=0.1)
    leak, msg = ipv6_mod.summarize(probe)
    assert leak


def test_ipv6_summary_blocked():
    probe = ipv6_mod.Ipv6Probe(reachable=False, target="x", latency=0.1)
    leak, _ = ipv6_mod.summarize(probe)
    assert not leak


def test_extract_ip_json():
    class Resp:
        def json(self):
            return {"IP": "1.2.3.4", "IsTor": True}

        text = "{}"

    ip, is_tor = _extract_ip("https://check.torproject.org/api/ip", Resp())
    assert ip == "1.2.3.4" and is_tor is True


def test_extract_ip_text():
    class Resp:
        text = "5.6.7.8\n"

        def json(self):
            return {}

    ip, is_tor = _extract_ip("https://icanhazip.com", Resp())
    assert ip == "5.6.7.8" and is_tor is None


def test_verifier_cache(monkeypatch):
    v = ExitVerifier(cache_seconds=60)
    calls = {"n": 0}

    def fake_probe_once():
        calls["n"] += 1
        return IpProbe(ip="1.2.3.4", source="test")

    monkeypatch.setattr(v, "_probe_once", fake_probe_once)
    assert v.probe().ip == "1.2.3.4"
    assert v.probe().ip == "1.2.3.4"
    assert calls["n"] == 1  # cached
    v.probe(fresh=True)
    assert calls["n"] == 2
