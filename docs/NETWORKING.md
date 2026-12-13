# Networking

RouteRift's system-wide mode redirects traffic through Tor and **fails closed**.

## What is redirected

- **TCP** destined off-host is redirected to Tor's `TransPort` (default 9040).
- **DNS** (UDP and TCP port 53) is redirected to Tor's `DNSPort` (5353).

## What is excluded

- Loopback (`127.0.0.0/8`).
- The Tor process UID (`debian-tor`).
- Tor's own ports (ControlPort, SOCKS, TransPort, DNSPort).
- Configured LAN subnets (`exclude_subnets`).

## What is dropped

- **IPv6** when `ipv6_mode = "block"` — Tor does not transport IPv6.
- **Any egress not going through Tor** when the kill switch is on.

Tor does not carry general UDP. RouteRift does not silently leak it; unsupported
external traffic is dropped.

## Tables

RouteRift owns exactly one table, `inet routerift`. Applying routing deletes
and recreates *that table only*. It never runs `nft flush ruleset`,
`iptables -F`, or `ip6tables -F`, and never reuses another manager's table.

## Verification

`NetworkManager.enable()` snapshots `net.ipv4.ip_forward`, applies the table,
enables forwarding, then makes a real SOCKS request through Tor. If that probe
fails, every change is rolled back. `verify_egress()` retries three times.

## Status states

| State | Meaning |
|-------|---------|
| `ACTIVE` | Table applied, Tor reachable, forwarding on |
| `INACTIVE` | No RouteRift table |
| `TOR_DISCONNECTED` | Table may exist but ControlPort unreachable |
| `KILL_SWITCH` | Applied with kill switch enabled |
| `ERROR` | Assessment failed |

## DNS leak check

Queries `example.com` through Tor's DNSPort and through the system resolver.
A leak is asserted **only** when both answered identically. A failed system
path is reported as inconclusive, not as a pass.

## IPv6 leak check

Attempts a direct IPv6 TCP connection to well-known addresses. Success is a
leak. If IPv6 is disabled at the kernel, that is reported as no-leak.
