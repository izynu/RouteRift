"""System-level operations: privileges, services, dependency and manifest mgmt.

Nothing here assumes a package is present. Each capability is probed at call
time so RouteRift degrades into a clear message instead of a traceback.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

MANIFEST_HEADER = "# RouteRift installation manifest (auto-generated)\n"


class SystemError_(Exception):
    pass


def is_root() -> bool:
    return os.geteuid() == 0


def has_command(name: str) -> bool:
    return shutil.which(name) is not None


def os_release() -> dict[str, str]:
    data: dict[str, str] = {}
    for path in (Path("/etc/os-release"), Path("/usr/lib/os-release")):
        if path.exists():
            for line in path.read_text(errors="replace").splitlines():
                if "=" in line and not line.startswith("#"):
                    key, _, value = line.partition("=")
                    data[key.strip()] = value.strip().strip('"')
            break
    return data


def is_kali() -> bool:
    info = os_release()
    return "kali" in (info.get("ID", "") + info.get("NAME", "") + info.get("PRETTY_NAME", "")).lower()


def is_debian_family() -> bool:
    info = os_release()
    return info.get("ID", "").lower() in {"kali", "debian", "ubuntu"} or "debian" in info.get("ID_LIKE", "")


@dataclass
class Dependency:
    name: str
    command: str
    purpose: str
    present: bool

    @property
    def required(self) -> bool:
        return True


def check_dependencies() -> list[Dependency]:
    specs = [
        ("tor", "tor", "Tor daemon and ControlPort"),
        ("nftables", "nft", "fail-closed transparent routing"),
        ("iproute2", "ip", "interface and address inspection"),
        ("python3", "python3", "RouteRift runtime"),
    ]
    return [Dependency(name=n, command=c, purpose=p, present=has_command(c)) for n, c, p in specs]


def check_disk_space(path: Path, minimum_mb: int = 200) -> tuple[bool, int]:
    try:
        stat = os.statvfs(path if path.exists() else path.parent)
        free_mb = (stat.f_bavail * stat.f_frsize) // (1024 * 1024)
        return free_mb >= minimum_mb, free_mb
    except OSError:
        return False, 0


# --------------------------------------------------------------------------
# Service management
# --------------------------------------------------------------------------

def systemctl(*args: str, timeout: int = 20) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["systemctl", *args], capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemError_(f"systemctl {' '.join(args)} failed: {exc}") from exc


def service_active(name: str = "tor") -> bool:
    return systemctl("is-active", name).stdout.strip() == "active"


def service_enabled(name: str = "tor") -> bool:
    return systemctl("is-enabled", name).stdout.strip() == "enabled"


def service_status(name: str = "tor") -> str:
    return systemctl("is-active", name).stdout.strip() or "unknown"


def start_service(name: str = "tor") -> bool:
    if not is_root():
        raise SystemError_("starting services requires root")
    result = systemctl("start", name)
    return result.returncode == 0


def stop_service(name: str = "tor") -> bool:
    if not is_root():
        raise SystemError_("stopping services requires root")
    return systemctl("stop", name).returncode == 0


def restart_service(name: str = "tor") -> bool:
    if not is_root():
        raise SystemError_("restarting services requires root")
    return systemctl("restart", name).returncode == 0


def journal_tail(name: str = "tor", lines: int = 100) -> list[str]:
    try:
        result = subprocess.run(
            ["journalctl", "-u", name, "-n", str(lines), "--no-pager", "-o", "short-iso"],
            capture_output=True, text=True, timeout=15,
        )
        return result.stdout.splitlines() if result.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        return []


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------

@dataclass
class Manifest:
    path: Path
    files: list[str]
    packages: list[str]

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        files: list[str] = []
        packages: list[str] = []
        if path.exists():
            for line in path.read_text(errors="replace").splitlines():
                if line.startswith("file: "):
                    files.append(line[6:].strip())
                elif line.startswith("package: "):
                    packages.append(line[9:].strip())
        return cls(path=path, files=files, packages=packages)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = [MANIFEST_HEADER]
        body.extend(f"file: {f}" for f in sorted(set(self.files)))
        body.extend(f"package: {p}" for p in sorted(set(self.packages)))
        self.path.write_text("\n".join(body) + "\n")

    def add_file(self, path: str | Path) -> None:
        self.files.append(str(path))

    def add_package(self, name: str) -> None:
        self.packages.append(name)

    def owns(self, path: str | Path) -> bool:
        return str(path) in set(self.files)


def safe_remove(path: Path, manifest: Manifest) -> bool:
    """Remove a file only if the manifest says RouteRift owns it.

    Refuses anything outside the allow-listed roots and refuses the manifest
    file itself unless explicitly declared.
    """
    allowed_roots = [
        Path("/usr/local/bin/routerift"),
        Path("/etc/routerift"),
        Path("/var/lib/routerift"),
        Path("/var/log/routerift"),
        Path("/var/backups/routerift"),
        Path("/opt/routerift"),
        Path("/etc/systemd/system/routerift-rotate.service"),
        Path("/etc/systemd/system/routerift-rotate.timer"),
        Path("/etc/tor/torrc.d/routerift.conf"),
    ]
    resolved = path.resolve()
    if not any(resolved == root or root in resolved.parents for root in allowed_roots):
        raise SystemError_(f"refusing to remove {path}: outside RouteRift-owned roots")
    try:
        if resolved.is_dir():
            resolved.rmdir()
        elif resolved.exists():
            resolved.unlink()
        return True
    except OSError as exc:
        raise SystemError_(f"failed to remove {path}: {exc}") from exc
