# Troubleshooting

## ControlPort unreachable

Symptom: `TorUnavailable` or `ControlPort ... closed`.

```bash
systemctl status tor
ss -ltnp | grep 9051
```

Add a `ControlPort 127.0.0.1:9051` line (or let `install.sh` write the drop-in)
and restart Tor.

## Authentication failed

The cookie file is missing or unreadable. RouteRift tries
`/run/tor/control.authcookie` and the data-directory cookie. Run as root or as
a member of `debian-tor`.

## Rate-limited NEWNYM

Symptom: outcome `RATE_LIMITED`. Tor limits NEWNYM; RouteRift enforces a
10-second cooldown and surfaces the retry window. This is Tor behaving
correctly.

## Same exit IP after rotation

Symptom: outcome `SAME_EXIT`. A new circuit can reuse the previous exit. Rotate
again if you need a different address. This is reported, not hidden.

## Routing will not start

Preflight needs root, a running Tor, and listeners on TransPort and DNSPort.

```bash
ss -ltnup | grep -E '9040|5353'
```

The result fields name the exact missing precondition.

## DNS check says "inconclusive"

Tor's DNSPort did not answer. Enable `DNSPort` in Tor and re-run.

## IPv6 leak reported

Direct IPv6 egress succeeded. Set `ipv6_mode = "block"` (firewall) or
`"disable"` (kernel) in `network.toml`.

## apt is broken

If `apt-get` reports unmet dependencies unrelated to RouteRift (for example a
libc mismatch), fix the base system first with `apt --fix-broken install`. The
installer will not force it.

## Where to look

- `/var/log/routerift/routerift.log` — application
- `/var/log/routerift/install.log` — installer
- `journalctl -u tor` — Tor daemon
