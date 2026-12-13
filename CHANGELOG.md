# Changelog

All notable changes to RouteRift are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] — 2026-12-13

### Added
- Interactive terminal UI built on Textual with six menu sections, live status
  dots, per-operation step progress, elapsed timers, and a full result screen.
- Verified circuit rotation: `SIGNAL NEWNYM`, new-circuit detection, and
  exit-IP confirmation through the Tor SOCKS proxy. Rotation reports a typed
  outcome (`SUCCESS`, `SAME_EXIT`, `RATE_LIMITED`, `NO_NEW_CIRCUIT`, …);
  success is never claimed without verification.
- Automatic rotation with configurable interval (60s–24h), a systemd timer on
  Kali, and an in-process scheduler fallback. Serialised by a single lock.
- Fail-closed system-wide routing through a dedicated `inet routerift`
  nftables table, redirecting TCP to TransPort and DNS to DNSPort while
  dropping what Tor cannot carry.
- Diagnostics: Tor process, ControlPort auth, bootstrap, SOCKS routing, exit
  IP, transport listeners, DNS-leak and IPv6-leak checks with honest
  PASS/WARN/FAIL/SKIP statuses.
- `install.sh`, `update.sh` and `uninstall.sh` sharing one visual library,
  with dependency discovery, rollback, staging and manifest-based removal.
- Configuration layer with layered TOML (defaults → system → user) and strict
  validation; files written at mode 0600.
- Unit, security, integration and shell test suites.
- Multi-page "Liquid Glass" documentation website for GitHub Pages.

### Security
- RouteRift owns exactly one nftables table; it never flushes the global
  ruleset and never runs `iptables -F`.
- The uninstaller removes only manifest-owned files under allow-listed roots
  and never touches the system Tor package.
- The ControlPort is assumed to stay bound to localhost; the authentication
  cookie is never logged.

### Known limitations
- Tor does not carry general UDP; system-wide mode fails closed for it.
- A new circuit can reuse the previous exit relay; this is reported, not hidden.
- IPv6 is not transported by Tor; it is blocked by default.
