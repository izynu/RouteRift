"""Unit tests for the configuration layer."""

from __future__ import annotations

import pytest

from routerift.configuration import (
    AppConfig,
    ConfigError,
    NetworkConfig,
    Paths,
    TorConfig,
    _apply,
    load,
    parse_interval,
    validate_interval,
    write_defaults,
)


def test_parse_interval_units():
    assert parse_interval("90s") == 90
    assert parse_interval("15m") == 900
    assert parse_interval("2h") == 7200
    assert parse_interval("60") == 3600  # bare number means minutes


def test_parse_interval_rejects_bad():
    with pytest.raises(ConfigError):
        parse_interval("10s")
    with pytest.raises(ConfigError):
        parse_interval("15d")
    with pytest.raises(ConfigError):
        parse_interval("abc")
    with pytest.raises(ConfigError):
        parse_interval("")


def test_validate_interval_bounds():
    assert validate_interval(60) == 60
    assert validate_interval(86400) == 86400
    with pytest.raises(ConfigError):
        validate_interval(59)
    with pytest.raises(ConfigError):
        validate_interval(86401)


def test_apply_rejects_unknown_keys():
    with pytest.raises(ConfigError):
        _apply(AppConfig, {"not_a_field": 1})


def test_tor_port_validation():
    with pytest.raises(ConfigError):
        _apply(TorConfig, {"control_port": 70000})


def test_network_ipv6_mode_validation():
    assert _apply(NetworkConfig, {"ipv6_mode": "block"}).ipv6_mode == "block"
    with pytest.raises(ConfigError):
        _apply(NetworkConfig, {"ipv6_mode": "allow"})


def test_firewall_table_validation():
    with pytest.raises(ConfigError):
        _apply(NetworkConfig, {"firewall_table": "bad table!"})


def test_write_defaults_preserves_existing(tmp_path):
    paths = Paths(tmp_path / "etc", tmp_path / "var", tmp_path / "log", tmp_path / "bak")
    written = write_defaults(paths)
    assert len(written) == 3
    app_file = paths.config_dir / "app.toml"
    app_file.write_text("reduced_motion = true\n")
    again = write_defaults(paths)
    assert again == []  # nothing overwritten
    assert "reduced_motion = true" in app_file.read_text()


def test_roundtrip_load(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTERIFT_ROOT", str(tmp_path))
    paths = Paths(tmp_path / "etc", tmp_path / "var", tmp_path / "log", tmp_path / "bak")
    write_defaults(paths)
    settings = load()
    assert settings.app.history_size == 200
    assert settings.tor.control_port == 9051
    assert settings.network.kill_switch is True
