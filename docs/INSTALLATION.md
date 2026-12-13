# Installation

## Requirements

- Kali Linux (primary target) or Debian-family Linux.
- Tor with a ControlPort. The installer writes `/etc/tor/torrc.d/routerift.conf`
  when no drop-in exists.
- `nftables`, `iproute2`, Python 3.11+ with `venv`.
- Root for installation and for system-wide routing.

## Install

```bash
git clone https://github.com/izynu/RouteRift
cd RouteRift
sudo ./install.sh
```

The installer performs nine steps:

1. Operating-system check (Kali preferred, Debian-family tolerated).
2. Permissions and disk-space check (200 MB minimum).
3. Dependency discovery.
4. Dependency installation (never a full upgrade).
5. Application build into an isolated venv at `/opt/routerift`.
6. Configuration written to `/etc/routerift` (existing files preserved).
7. Tor drop-in written for ControlPort/TransPort/DNSPort.
8. systemd rotation units installed.
9. Validation and a manifest-backed summary.

Flags: `--yes`, `--no-deps`, `--prefix DIR`, `--dry-run`.

It is idempotent, and on failure it rolls back every file it created.

## Verify

```bash
routerift --version
routerift status
routerift health
```

A healthy install reports the ControlPort authenticated, bootstrap at 100%,
and a SOCKS request that confirms a Tor exit.

## Paths

| Path | Purpose |
|------|---------|
| `/opt/routerift` | Application and venv |
| `/usr/local/bin/routerift` | CLI symlink |
| `/etc/routerift` | Configuration (0600) |
| `/var/lib/routerift` | State and manifest |
| `/var/log/routerift` | Logs |
| `/var/backups/routerift` | Update backups |

## Tor ControlPort manually

If you manage Tor yourself, add:

```
ControlPort 127.0.0.1:9051
CookieAuthentication 1
TransPort 127.0.0.1:9040
DNSPort 127.0.0.1:5353
```

Keep the ControlPort bound to localhost.

## Update and uninstall

```bash
sudo ./update.sh --check
sudo ./update.sh
sudo ./uninstall.sh --dry-run
sudo ./uninstall.sh --purge     # requires typing "RouteRift"
```

The updater backs up, stages, validates and rolls back automatically. The
uninstaller removes only manifest-owned files and never touches the system Tor
package.
