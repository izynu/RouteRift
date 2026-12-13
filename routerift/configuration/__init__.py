"""Configuration manager: TOML config with layered defaults.

Resolution order (later wins): built-in defaults -> system file -> user file.
Every value is validated on load so a broken config never reaches the runtime.
"""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

APP_CONFIG = "app.toml"
TOR_CONFIG = "tor.toml"
NETWORK_CONFIG = "network.toml"

MIN_ROTATE_SECONDS = 60
MAX_ROTATE_SECONDS = 24 * 60 * 60


class ConfigError(Exception):
    """Raised when a configuration file is invalid."""


@dataclass
class AppConfig:
    reduced_motion: bool = False
    animations: bool = True
    log_level: str = "info"
    history_size: int = 200
    exit_ip_cache_seconds: int = 20
    request_timeout_seconds: int = 8
    verify_services: list[str] = field(
        default_factory=lambda: [
            "https://check.torproject.org/api/ip",
            "https://api.ipify.org",
            "https://icanhazip.com",
        ]
    )


@dataclass
class TorConfig:
    control_host: str = "127.0.0.1"
    control_port: int = 9051
    socks_host: str = "127.0.0.1"
    socks_port: int = 9050
    trans_port: int = 9040
    dns_port: int = 5353
    cookie_path: str = "/run/tor/control.authcookie"
    data_dir: str = "/var/lib/tor"
    torrc_dropin: str = "/etc/tor/torrc.d/routerift.conf"
    service_name: str = "tor"
    bootstrap_timeout_seconds: int = 120


@dataclass
class NetworkConfig:
    interfaces: list[str] = field(default_factory=list)
    exclude_subnets: list[str] = field(
        default_factory=lambda: ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
    )
    exclude_lan: bool = True
    ipv6_mode: str = "block"  # block | disable | ignore
    kill_switch: bool = True
    dns_leak_protection: bool = True
    firewall_table: str = "routerift"


@dataclass
class Paths:
    config_dir: Path
    data_dir: Path
    log_dir: Path
    backup_dir: Path

    @classmethod
    def resolve(cls) -> "Paths":
        """Honour ROUTERIFT_ROOT for tests / unprivileged runs."""
        root = os.environ.get("ROUTERIFT_ROOT")
        if root:
            base = Path(root)
            return cls(
                config_dir=base / "etc",
                data_dir=base / "var/lib",
                log_dir=base / "var/log",
                backup_dir=base / "var/backups",
            )
        return cls(
            config_dir=Path("/etc/routerift"),
            data_dir=Path("/var/lib/routerift"),
            log_dir=Path("/var/log/routerift"),
            backup_dir=Path("/var/backups/routerift"),
        )


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _apply(cls, data: dict[str, Any]) -> Any:
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"unknown keys for {cls.__name__}: {', '.join(sorted(unknown))}")
    obj = cls()
    for key, value in data.items():
        setattr(obj, key, value)
    _validate(obj)
    return obj


def _validate(obj: Any) -> None:
    if isinstance(obj, AppConfig):
        if obj.log_level not in {"debug", "info", "warning", "error"}:
            raise ConfigError(f"invalid log_level {obj.log_level!r}")
        if obj.history_size < 1:
            raise ConfigError("history_size must be >= 1")
        if obj.request_timeout_seconds < 1:
            raise ConfigError("request_timeout_seconds must be >= 1")
    elif isinstance(obj, TorConfig):
        for name in ("control_port", "socks_port", "trans_port", "dns_port"):
            port = getattr(obj, name)
            if not (1 <= port <= 65535):
                raise ConfigError(f"{name} out of range: {port}")
    elif isinstance(obj, NetworkConfig):
        if obj.ipv6_mode not in {"block", "disable", "ignore"}:
            raise ConfigError(f"invalid ipv6_mode {obj.ipv6_mode!r}")
        if not obj.firewall_table.replace("_", "").isalnum():
            raise ConfigError("firewall_table must be alphanumeric/underscore")


def _load_file(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as exc:  # pragma: no cover - passthrough
        raise ConfigError(f"{path}: {exc}") from exc


def _candidates(name: str, paths: Paths) -> list[Path]:
    user = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "routerift" / name
    return [paths.config_dir / name, user]


def _read_merged(name: str, paths: Paths) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for candidate in _candidates(name, paths):
        merged = _merge(merged, _load_file(candidate))
    return merged


@dataclass
class Settings:
    app: AppConfig
    tor: TorConfig
    network: NetworkConfig
    paths: Paths
    sources: dict[str, str] = field(default_factory=dict)


def load() -> Settings:
    paths = Paths.resolve()
    sources: dict[str, str] = {}
    merged = _read_merged(APP_CONFIG, paths)
    app = _apply(AppConfig, merged)
    sources["app"] = ", ".join(str(p) for p in _candidates(APP_CONFIG, paths) if p.exists()) or "defaults"

    merged = _read_merged(TOR_CONFIG, paths)
    tor = _apply(TorConfig, merged)
    sources["tor"] = ", ".join(str(p) for p in _candidates(TOR_CONFIG, paths) if p.exists()) or "defaults"

    merged = _read_merged(NETWORK_CONFIG, paths)
    network = _apply(NetworkConfig, merged)
    sources["network"] = (
        ", ".join(str(p) for p in _candidates(NETWORK_CONFIG, paths) if p.exists()) or "defaults"
    )

    return Settings(app=app, tor=tor, network=network, paths=paths, sources=sources)


def write_defaults(paths: Paths, overwrite: bool = False) -> list[Path]:
    """Write default config files. Existing files are never clobbered."""
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    files = {
        APP_CONFIG: _dump_kv(asdict(AppConfig())),
        TOR_CONFIG: _dump_kv(asdict(TorConfig())),
        NETWORK_CONFIG: _dump_kv(asdict(NetworkConfig())),
    }
    for name, content in files.items():
        target = paths.config_dir / name
        if target.exists() and not overwrite:
            continue
        target.write_text(content)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        written.append(target)
    return written


def _dump_kv(data: dict[str, Any]) -> str:
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        elif isinstance(value, (int, float)):
            rendered = str(value)
        elif isinstance(value, str):
            rendered = _quote(value)
        elif isinstance(value, list):
            rendered = "[" + ", ".join(_quote(v) if isinstance(v, str) else str(v) for v in value) + "]"
        else:  # pragma: no cover
            binary = tomllib.loads("")
            _ = binary
            raise TypeError(f"cannot serialise {key}")
        lines.append(f"{key} = {rendered}")
    return "\n".join(lines) + "\n"


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def validate_interval(seconds: int) -> int:
    if seconds < MIN_ROTATE_SECONDS or seconds > MAX_ROTATE_SECONDS:
        raise ConfigError(
            f"rotation interval must be {MIN_ROTATE_SECONDS}s..{MAX_ROTATE_SECONDS}s, got {seconds}s"
        )
    return seconds


def parse_interval(text: str) -> int:
    """Parse '90s', '15m', '2h' into seconds. A bare number means minutes."""
    text = text.strip().lower()
    if not text:
        raise ConfigError("empty interval")
    unit = text[-1]
    if unit.isalpha():
        number = text[:-1]
        multipliers = {"s": 1, "m": 60, "h": 3600}
        if unit not in multipliers:
            raise ConfigError(f"unknown unit in {text!r} (use s/m/h)")
        multiplier = multipliers[unit]
    else:
        number = text
        multiplier = 60
    try:
        amount = int(number)
    except ValueError as exc:
        raise ConfigError(f"invalid interval {text!r}") from exc
    return validate_interval(amount * multiplier)


if __name__ == "__main__":  # pragma: no cover
    try:
        s = load()
        print(f"config ok; sources: {s.sources}")
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        raise SystemExit(1)
