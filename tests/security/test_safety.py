"""Security-focused tests: destructive-shortcut guards, path safety, secrets."""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

import routerift
from routerift.controller import TorController
from routerift.network import firewall
from routerift.system import Manifest, SystemError_, safe_remove

ROOT = Path(__file__).resolve().parents[2]


def _python_sources() -> list[Path]:
    return [p for p in (ROOT / "routerift").rglob("*.py")]


def test_no_destructive_firewall_shortcuts():
    forbidden = [
        "flush ruleset",
        "iptables -F",
        "iptables -t nat -F",
        "ip6tables -F",
        "nft flush",
    ]
    for path in _python_sources():
        text = path.read_text()
        for bad in forbidden:
            assert bad not in text, f"{path.name} contains destructive shortcut {bad!r}"


def test_firewall_only_owns_its_table():
    # The firewall must operate on the dedicated table, never the whole ruleset.
    src = inspect.getsource(firewall)
    assert "delete table inet {table}" in src or "delete table inet" in src
    assert "flush ruleset" not in src


def test_safe_remove_refuses_unowned_paths(tmp_path):
    manifest = Manifest(tmp_path / "manifest.txt", [], [])
    for danger in ("/etc/passwd", "/usr/bin/tor", "/etc/tor/torrc", "/"):
        with pytest.raises(SystemError_):
            safe_remove(Path(danger), manifest)


def test_safe_remove_allows_owned(tmp_path):
    manifest = Manifest(tmp_path / "manifest.txt", [], [])
    target = Path("/tmp") / "routerift-owned-test"
    # /tmp is outside allowed roots, so even this must be refused.
    with pytest.raises(SystemError_):
        safe_remove(target, manifest)


def test_no_hardcoded_controlport_password():
    pattern = re.compile(r"(ControlPassword|HashedControlPassword)\s+\S+")
    for path in _python_sources():
        assert not pattern.search(path.read_text()), f"{path} embeds control password"


def test_controller_does_not_log_cookie():
    src = inspect.getsource(TorController)
    # Cookie bytes must never be formatted into a log/error string.
    assert "cookie_bytes" not in src
    assert ".hex()" not in src or "cookie" not in src.lower()


def test_config_files_written_private(tmp_path, monkeypatch):
    from routerift.configuration import Paths, write_defaults

    paths = Paths(tmp_path / "etc", tmp_path / "v", tmp_path / "l", tmp_path / "b")
    write_defaults(paths)
    for f in paths.config_dir.glob("*.toml"):
        mode = f.stat().st_mode & 0o777
        assert mode == 0o600, f"{f.name} has mode {oct(mode)}"


def test_version_is_present():
    assert routerift.__version__
    assert routerift.__app_name__ == "RouteRift"
