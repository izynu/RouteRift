# Configuration

RouteRift merges three layers, later wins:

1. Built-in defaults.
2. `/etc/routerift/<file>.toml`.
3. `~/.config/routerift/<file>.toml`.

Unknown keys are rejected so a typo fails loudly. Files are written at mode
`0600`; directories at `0750`.

## app.toml

| Key | Default | Meaning |
|-----|---------|---------|
| `reduced_motion` | `false` | Reduce animations |
| `animations` | `true` | Enable animated progress |
| `log_level` | `"info"` | `debug`/`info`/`warning`/`error` |
| `history_size` | `200` | Rotation history entries |
| `exit_ip_cache_seconds` | `20` | Exit-IP cache TTL |
| `request_timeout_seconds` | `8` | Per-request timeout |
| `verify_services` | see below | IP-verification endpoints |

## tor.toml

| Key | Default |
|-----|---------|
| `control_host` / `control_port` | `127.0.0.1` / `9051` |
| `socks_host` / `socks_port` | `127.0.0.1` / `9050` |
| `trans_port` | `9040` |
| `dns_port` | `5353` |
| `cookie_path` | `/run/tor/control.authcookie` |
| `service_name` | `tor` |

## network.toml

| Key | Default | Meaning |
|-----|---------|---------|
| `exclude_subnets` | RFC1918 ranges | Redirected-away destinations |
| `exclude_lan` | `true` | Honour the exclusions |
| `ipv6_mode` | `"block"` | `block` / `disable` / `ignore` |
| `kill_switch` | `true` | Drop non-Tor egress |
| `dns_leak_protection` | `true` | Compare DNSPort vs system |
| `firewall_table` | `"routerift"` | nftables table name |

## Scheduler

Intervals accept `90s`, `15m`, `2h` (bare numbers mean minutes), within
60 seconds to 24 hours. State persists to `/var/lib/routerift/schedule.json`.

## Environment

`ROUTERIFT_ROOT=/some/dir` relocates config/data/log/backup under a test
prefix. Useful for CI and unprivileged runs.
