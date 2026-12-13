# Security

RouteRift is a privileged network tool. This document states what it
guarantees, what it refuses to do, and what stays the operator's responsibility.

## ControlPort

- Bound to `127.0.0.1` by configuration; RouteRift never exposes it publicly.
- Authenticates with cookie auth (SAFECOOKIE-capable via Stem).
- Never logs cookie bytes, passwords, or authentication material.
- Reuses a single authenticated connection.

## Firewall

- Owns exactly one nftables table (`inet routerift`).
- Never flushes the global ruleset, never runs `iptables -F`, never touches
  another manager's table.
- Enabled with a fail-closed intercept chain: non-Tor egress is dropped.
- Rolled back if the post-apply SOCKS probe fails.

## Installation and removal

- The installer records every file it creates in
  `/var/lib/routerift/manifest.txt`.
- The uninstaller removes only manifest-owned paths under allow-listed roots.
  It refuses `/etc`, `/usr`, `/var/lib`, and anything outside its own tree.
- It never removes the system Tor package or `/etc/tor` contents it did not
  create.
- Purge mode requires typing `RouteRift`.

## Files and permissions

- Config files: `0600`.
- Config/data/log/backup directories: `0750`.
- Rotation service runs with `NoNewPrivileges`, `ProtectSystem=strict`,
  `ProtectHome`, and a narrow `ReadWritePaths`.

## Honesty guarantees

- Rotation reports `SUCCESS` only after a new circuit and a changed exit IP
  are both observed.
- Leak checks report `inconclusive` when they cannot measure.
- No command claims success it did not verify.

## Operator responsibilities

- Only run RouteRift on systems you are authorized to administer.
- Tor Browser and the system Tor daemon are independent. RouteRift controls the
  system daemon; it never edits Tor Browser's private configuration. Running
  both can produce Tor-over-Tor.
- IPv6 and UDP are not carried by Tor; keep them blocked unless you have
  another control in place.
- The ControlPort on other hosts, containers, or network namespaces is out of
  scope unless you have verified routing there yourself.
