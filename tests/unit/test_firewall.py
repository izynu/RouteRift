"""Unit tests for firewall rule generation and safety guards."""

from __future__ import annotations

import pytest

from routerift.network import firewall
from routerift.network.firewall import (
    Firewall,
    FirewallError,
    RoutingProfile,
    render_ruleset,
    render_teardown,
    table_exists,
)


def test_ruleset_contains_fail_closed_drop():
    script = render_ruleset(RoutingProfile(tor_uid=107))
    assert "add table inet routerift" in script
    assert "drop" in script
    assert "redirect to :9040" in script
    assert "redirect to :5353" in script
    # The kill-switch drop must come from the intercept chain.
    assert "intercept" in script


def test_ruleset_never_flushes_global():
    script = render_ruleset(RoutingProfile())
    for forbidden in ("flush ruleset", "flush table ip", "iptables -F"):
        assert forbidden not in script


def test_ruleset_excludes_tor_uid_and_loopback():
    script = render_ruleset(RoutingProfile(tor_uid=123))
    assert "skuid 123 accept" in script
    assert "127.0.0.0/8 accept" in script


def test_ruleset_ipv6_block():
    script = render_ruleset(RoutingProfile(ipv6_mode="block"))
    assert "nfproto ipv6 drop" in script


def test_ruleset_ipv6_ignore():
    script = render_ruleset(RoutingProfile(ipv6_mode="ignore"))
    assert "nfproto ipv6 accept" in script


def test_ruleset_rejects_bad_subnet():
    with pytest.raises(ValueError):
        render_ruleset(RoutingProfile(exclude_subnets=["not-a-cidr"]))


def test_ruleset_rejects_bad_port():
    with pytest.raises(FirewallError):
        render_ruleset(RoutingProfile(trans_port=99999))


def test_kill_switch_off_omits_drop():
    script = render_ruleset(RoutingProfile(kill_switch=False))
    assert "intercept drop" not in script


def test_teardown_targets_only_owned_table():
    assert render_teardown() == "delete table inet routerift\n"
    assert render_teardown("custom") == "delete table inet custom\n"


def test_require_without_root(monkeypatch):
    fw = Firewall(RoutingProfile())
    monkeypatch.setattr(firewall.os, "geteuid", lambda: 1000)
    with pytest.raises(firewall.FirewallUnavailable):
        fw.require()


def test_table_exists_false_without_nft(monkeypatch):
    monkeypatch.setattr(firewall, "nft_available", lambda: False)
    assert table_exists() is False
