"""Shared fixtures. Integration tests require a live Tor; they skip cleanly."""

from __future__ import annotations

import os
import socket

import pytest

from routerift.controller import TorController, port_open
from routerift.verification import ExitVerifier


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


CONTROL_PORT = _env_int("ROUTERIFT_TEST_CONTROL_PORT", 9051)
SOCKS_PORT = _env_int("ROUTERIFT_TEST_SOCKS_PORT", 9050)
COOKIE = os.environ.get("ROUTERIFT_TEST_COOKIE")


@pytest.fixture(scope="session")
def tor_available() -> bool:
    return port_open("127.0.0.1", CONTROL_PORT)


@pytest.fixture()
def controller(tor_available):
    if not tor_available:
        pytest.skip(f"Tor ControlPort {CONTROL_PORT} not reachable")
    c = TorController("127.0.0.1", CONTROL_PORT, cookie_path=COOKIE)
    yield c
    c.close()


@pytest.fixture()
def verifier():
    v = ExitVerifier(socks_host="127.0.0.1", socks_port=SOCKS_PORT, timeout=10)
    if not port_open("127.0.0.1", SOCKS_PORT):
        pytest.skip(f"Tor SOCKS {SOCKS_PORT} not reachable")
    return v


@pytest.fixture()
def isolated_root(tmp_path, monkeypatch):
    """Point ROUTERIFT_ROOT at a temp dir so config/logs stay isolated."""
    monkeypatch.setenv("ROUTERIFT_ROOT", str(tmp_path))
    return tmp_path
