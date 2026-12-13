# Architecture

RouteRift is a Python 3.11+ application. It talks to Tor's ControlPort with
[Stem](https://stem.torproject.org/), verifies exit IPs through the SOCKS
proxy with `requests`, and renders a terminal UI with
[Textual](https://textual.textualize.io/). System routing is applied with
`nft`.

## Layers

```
┌──────────────────────────────────────────────────────────────┐
│  cli/tui.py          Textual app: menus, workers, modals      │
├──────────────────────────────────────────────────────────────┤
│  cli/operations.py   Shared action handlers → OpResult        │
├──────────────────────────────────────────────────────────────┤
│  circuit/            rotation: NEWNYM → new circuit → verify   │
│  verification/       exit-IP probes through SOCKS             │
│  network/            firewall (nft), routing, dns, ipv6       │
│  diagnostics/        health, socks, dns-leak, ipv6-leak       │
│  scheduler/          auto-rotation state + systemd timer      │
├──────────────────────────────────────────────────────────────┤
│  controller/         ControlPort connection + signals         │
├──────────────────────────────────────────────────────────────┤
│  configuration/  logging/  system/                            │
└──────────────────────────────────────────────────────────────┘
```

The operation layer is the single source of truth: the TUI calls it through a
Textual worker, and the CLI (`routerift rotate --non-interactive`) calls the
same handlers from the systemd timer. Both paths produce identical reports.

## Rotation flow

A rotation is only reported as `SUCCESS` when every stage holds:

1. **ControlPort reachable** — TCP connect to `control_port`.
2. **Authenticated** — cookie auth via Stem; bootstrap confirmed at 100%.
3. **NEWNYM accepted** — `SIGNAL NEWNYM`; a 552 reply becomes `RATE_LIMITED`.
4. **New circuit built** — because NEWNYM only marks circuits dirty, a fresh
   SOCKS request forces Tor to build a new path; we poll `circuit-status` for a
   circuit id we did not see before.
5. **Exit verified** — a fresh request through SOCKS returns an IP; if it
   matches the previous one the outcome is `SAME_EXIT`, not success.

The whole operation is guarded by a single lock, so two rotations cannot run
concurrently.

## Firewall model

`network/firewall.py` generates an nftables script from a pure
`RoutingProfile`. `render_ruleset()` returns text that the test suite asserts
on; `Firewall.apply()` replays it with `nft -f -` after deleting only the
`inet routerift` table. Two chains:

- `output_type` (nat, hook output) redirects TCP to TransPort and DNS to
  DNSPort, after accepting loopback, the Tor UID and the ControlPort.
- `intercept` (filter, hook output) drops anything not going through Tor when
  the kill switch is enabled — the fail-closed guarantee.

RouteRift never calls `nft flush ruleset` or `iptables -F`.

## Open flow

```
routerift → controller.connect() → authenticate → read bootstrap
          → circuit.rotate() → verification.probe()
          → operations.OpResult → tui.ResultModal
```

## State on disk

| Path | Contents |
|------|----------|
| `/etc/routerift/*.toml` | Layered configuration (0600) |
| `/var/lib/routerift/manifest.txt` | Files the installer created |
| `/var/lib/routerift/schedule.json` | Scheduler state |
| `/var/log/routerift/*.log` | Application and installer logs |
| `/var/backups/routerift/` | Update backups |

## Testing

- `tests/unit` — config, firewall generation, DNS/IPv6 parsing, menus, scheduler.
- `tests/security` — no destructive shortcuts, path-removal guards, secret hygiene.
- `tests/integration` — live Tor (skipped when no daemon is reachable).
- `tests/shell` — `scripts/common.sh` behaviour without bats.
