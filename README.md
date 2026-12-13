<div align="center">

# RouteRift

**Shift Circuits. Control Routes.**

An interactive terminal-based Tor network and circuit controller for Kali Linux.

[![tests](https://github.com/izynu/RouteRift/actions/workflows/tests.yml/badge.svg)](https://github.com/izynu/RouteRift/actions/workflows/tests.yml)
[![pages](https://github.com/izynu/RouteRift/actions/workflows/pages.yml/badge.svg)](https://izynu.github.io/RouteRift/)
[![license: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-22d3ee.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.11%2B-a78bfa.svg)](pyproject.toml)
[![platform](https://img.shields.io/badge/platform-Kali%20Linux-34d399.svg)](#supported-platform)

[Website](https://izynu.github.io/RouteRift/) · [Documentation](docs/) · [Commands](docs/COMMANDS.md) · [Report an issue](https://github.com/izynu/RouteRift/issues)

</div>

---

RouteRift drives Tor's ControlPort directly. It rotates circuits over
`SIGNAL NEWNYM`, confirms the new exit IP through the SOCKS proxy, and
optionally routes system traffic through Tor's TransPort and DNSPort with a
fail-closed nftables table. Every operation reports what it actually observed —
success is never assumed.

## Features

- **Interactive TUI** — six menu sections, live status, per-operation progress
  and elapsed timers, result screens.
- **Verified rotation** — `SUCCESS` only after a new circuit *and* a changed
  exit IP are observed. Rate limits surface as `RATE_LIMITED`, never as success.
- **Automatic rotation** — configurable interval (60s–24h), systemd timer on
  Kali, in-process fallback elsewhere, single-lock serialisation.
- **Fail-closed routing** — TCP → TransPort, DNS → DNSPort, everything else
  dropped when the kill switch is on. One dedicated nftables table.
- **Honest diagnostics** — health, SOCKS, DNS-leak and IPv6-leak checks that
  report `inconclusive` when they cannot measure.
- **Safe lifecycle** — idempotent installer with rollback, staged updater with
  automatic rollback, manifest-based uninstaller.

## Supported platform

Kali Linux (primary). Debian-family distributions are tolerated. Requires Tor
with a ControlPort, nftables, and Python 3.11+.

## Requirements

| Component | Purpose |
|-----------|---------|
| Tor (ControlPort enabled) | Rotation and circuit control |
| nftables | Fail-closed transparent routing |
| Python 3.11+ with venv | Runtime |
| Root | Installation and system-wide routing |

## Installation

```bash
git clone https://github.com/izynu/RouteRift
cd RouteRift
sudo ./install.sh
```

The installer discovers dependencies, builds an isolated venv at
`/opt/routerift`, writes config to `/etc/routerift`, adds a Tor drop-in, installs
the rotation timer, and validates the result. It is idempotent and rolls back on
failure. Flags: `--yes`, `--no-deps`, `--prefix DIR`, `--dry-run`.

## Usage

```bash
routerift                 # interactive TUI
routerift status          # one-shot status
routerift rotate          # rotate + verify
routerift health          # full health check
routerift rotate --non-interactive   # what the systemd timer runs
```

### Main menu

```
ROUTERIFT :: NETWORK CONTROL
────────────────────────────
 SERVICE    ● RUNNING
 ROUTING    ● INACTIVE
 TOR        ● CONNECTED
 EXIT IP    192.42.116.46
 ROTATION   idle

 1. Connection Management
 2. IP & Circuit Management
 3. Automatic Rotation
 4. Network Diagnostics
 5. Configuration & Settings
 6. Logs & Activity
 0. Exit
```

### Sample rotation (real output)

```
CIRCUIT ROTATION
================

  Outcome       : SUCCESS
  Previous IP   : 192.42.116.18
  Current IP    : 109.70.100.1
  New circuit   : 186
  Exit node     : artikel10ber110 (74AD0C82)

  DONE Checking Tor service — ControlPort reachable
  DONE Authenticating ControlPort — authenticated
  DONE Requesting NEWNYM — NEWNYM accepted
  DONE Waiting for new circuit — circuit 186 via artikel10ber110 (74AD0C82)
  DONE Verifying exit IP — exit 109.70.100.1

  Status  : SUCCESS
  Elapsed : 7.96s
```

### Sample health check (real output)

```
[PASS] ✓ Tor process      tor is running
[PASS] ✓ ControlPort      authenticated
[PASS] ✓ Bootstrap        100% — circuit-capable
[PASS] ✓ SOCKS5 proxy     traffic routed through Tor
[PASS] ✓ Exit IP          192.42.116.18 (confirmed Tor exit)
[WARN] ! DNS leak         inconclusive: Tor DNSPort did not answer
[PASS] ✓ IPv6 leak        no IPv6 egress
[WARN] ! Firewall         routing inactive (no RouteRift table)
```

## CLI commands

| Command | Description |
|---------|-------------|
| `routerift` | Interactive TUI |
| `routerift --version` | Version |
| `routerift status` | Status summary |
| `routerift rotate` | Rotate + verify |
| `routerift rotate --non-interactive` | Timer mode (exit 1 on failure) |
| `routerift health` | Full health check |
| `routerift menu <id>` | Print a menu |
| `routerift config` | Effective configuration |
| `routerift diagnostics` | Diagnostics + JSON export |

See [docs/COMMANDS.md](docs/COMMANDS.md) for every menu entry.

## Automatic rotation

Set an interval in the UI or via the scheduler (e.g. `15m`). On Kali the timer
`routerift-rotate.timer` runs `routerift rotate --non-interactive`. State is
kept in `/var/lib/routerift/schedule.json`. The rotation manager holds a single
lock, so runs never overlap; Tor's NEWNYM cooldown is respected.

## System-wide routing

With routing enabled, RouteRift creates a dedicated `inet routerift` nftables
table that:

- redirects TCP to Tor's TransPort and DNS to Tor's DNSPort,
- excludes loopback, the Tor UID and Tor's own ports,
- drops IPv6 and any non-Tor egress (fail-closed).

It never flushes your ruleset. See [docs/NETWORKING.md](docs/NETWORKING.md).

## Configuration

Layered TOML: defaults → `/etc/routerift/*.toml` → `~/.config/routerift/*.toml`.
Unknown keys are rejected. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Security

- ControlPort stays on localhost; cookie auth only; never logs secrets.
- Owns exactly one firewall table; no global flushes.
- Uninstaller removes only manifest-owned files, never the Tor package.
- Rotation success requires a new circuit and a changed, verified exit IP.

Full details in [docs/SECURITY.md](docs/SECURITY.md).

## Known limitations

- Tor does not carry general UDP; system-wide mode fails closed for it.
- A new circuit can reuse the previous exit relay (`SAME_EXIT`, reported).
- IPv6 is not transported by Tor and is blocked by default.
- The ControlPort is single-host; containers and network namespaces are
  out of scope unless you verify routing there yourself.

## Troubleshooting

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). Logs live in
`/var/log/routerift/`.

## Uninstall

```bash
sudo ./uninstall.sh            # keep config/logs
sudo ./uninstall.sh --purge    # remove everything (requires typing "RouteRift")
sudo ./uninstall.sh --dry-run  # show the plan
```

## Testing

```bash
pip install -e ".[test]" shellcheck-py
pytest tests/unit tests/security
shellcheck -x install.sh update.sh uninstall.sh scripts/common.sh
bash tests/shell/test_common.sh
# live Tor (optional):
ROUTERIFT_TEST_CONTROL_PORT=19051 ROUTERIFT_TEST_SOCKS_PORT=19050 \
ROUTERIFT_TEST_COOKIE=/path/to/control_auth_cookie pytest tests/integration -m integration
```

## Project

- Repository: <https://github.com/izynu/RouteRift>
- Website: <https://izynu.github.io/RouteRift/>

## License

AGPL-3.0. See [LICENSE](LICENSE).
