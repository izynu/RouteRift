#!/usr/bin/env python3
"""Generate the remaining RouteRift site pages from a shared shell.

This keeps header/nav/footer identical across pages without a build step in
the deployed site; the generator is a dev convenience, and the HTML it emits
is what GitHub Pages serves.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent

NAV = [
    ("index.html", "Home"),
    ("features.html", "Features"),
    ("commands.html", "Commands"),
    ("installation.html", "Install"),
    ("architecture.html", "Architecture"),
    ("configuration.html", "Configuration"),
    ("troubleshooting.html", "Troubleshooting"),
    ("changelog.html", "Changelog"),
]


def nav_html(active: str) -> str:
    links = []
    for href, label in NAV:
        current = ' aria-current="page"' if href == active else ""
        links.append(f'        <a href="{href}"{current}>{label}</a>')
    links.append('        <a href="https://github.com/izynu/RouteRift" target="_blank" rel="noopener">GitHub</a>')
    return "\n".join(links)


def shell(active: str, title: str, description: str, body: str, doc_nav: list[tuple[str, str]] | None = None) -> str:
    doc = ""
    if doc_nav:
        items = "\n".join(f'        <a href="#{anchor}">{label}</a>' for anchor, label in doc_nav)
        doc = f"""      <aside class="doc-nav" aria-label="On this page">
{items}
      </aside>
"""
    content_class = "doc-content" if doc_nav else "doc-content"
    body_wrap = f"""    <div class="wrap doc-body">
{doc}      <div class="{content_class}">
{body}
      </div>
    </div>"""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} — RouteRift</title>
  <meta name="description" content="{description}">
  <link rel="canonical" href="https://izynu.github.io/RouteRift/{active}">
  <link rel="icon" href="assets/logo.svg" type="image/svg+xml">
  <link rel="stylesheet" href="css/main.css">
  <link rel="stylesheet" href="css/liquid-glass.css">
  <link rel="stylesheet" href="css/animations.css">
</head>
<body>
  <header class="site-header">
    <div class="wrap nav">
      <a class="brand" href="./"><span class="mark"></span> RouteRift</a>
      <button class="nav-toggle" aria-expanded="false" aria-label="Toggle navigation">☰</button>
      <nav class="nav-links" aria-label="Primary">
{nav_html(active)}
      </nav>
    </div>
  </header>

  <main>
    <section class="doc-hero">
      <div class="wrap">
        <span class="eyebrow">RouteRift documentation</span>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
    </section>
{body_wrap}
  </main>

  <footer class="site-footer">
    <div class="wrap footer-grid">
      <div>
        <a class="brand" href="./"><span class="mark"></span> RouteRift</a>
        <p style="margin-top:0.8rem;max-width:36ch">An interactive Tor network and circuit controller for Kali Linux. Shift Circuits. Control Routes.</p>
      </div>
      <div>
        <h4>Documentation</h4>
        <a href="installation.html">Installation</a>
        <a href="commands.html">Commands</a>
        <a href="configuration.html">Configuration</a>
        <a href="architecture.html">Architecture</a>
      </div>
      <div>
        <h4>Project</h4>
        <a href="https://github.com/izynu/RouteRift" target="_blank" rel="noopener">GitHub</a>
        <a href="changelog.html">Changelog</a>
        <a href="troubleshooting.html">Troubleshooting</a>
        <a href="features.html">Features</a>
      </div>
    </div>
  </footer>

  <script src="js/main.js"></script>
  <script src="js/copy-button.js"></script>
</body>
</html>
"""


# --------------------------------------------------------------------------
PAGES: dict[str, tuple[str, str, str, list[tuple[str, str]] | None]] = {}

PAGES["features.html"] = (
    "Features",
    "Everything RouteRift implements, with the guarantees behind each capability.",
    """
      <h2 id="routing">System-wide Tor routing</h2>
      <p>RouteRift redirects supported TCP through Tor's TransPort and DNS through Tor's DNSPort using a dedicated <code>inet routerift</code> nftables table. Loopback, the Tor process UID, the ControlPort and explicit LAN exceptions are excluded before redirection. Anything the table cannot carry is dropped.</p>
      <div class="note warn">Tor does not carry general UDP. In system-wide mode, non-TCP external traffic fails closed by design.</div>

      <h2 id="manual">Manual rotation</h2>
      <p>Each rotation runs five checks: ControlPort reachable, authenticated, NEWNYM accepted, a new circuit built, and the exit IP verified through SOCKS. The result names the exact outcome — <code>SUCCESS</code>, <code>SAME_EXIT</code>, <code>RATE_LIMITED</code>, <code>NO_NEW_CIRCUIT</code> or a failure.</p>

      <h2 id="auto">Automatic rotation</h2>
      <p>Scheduled rotation uses a systemd timer on Kali and falls back to an in-process scheduler elsewhere. Intervals are validated between 60 seconds and 24 hours. The rotation manager holds a single lock, so two rotations can never overlap.</p>

      <h2 id="circuits">Circuit intelligence</h2>
      <ul>
        <li>Live circuit list with exit relay nickname and fingerprint.</li>
        <li>NEWNYM rate-limit handling with the retry window Tor reports.</li>
        <li>Rotation history: previous IP, current IP, outcome and elapsed time.</li>
      </ul>

      <h2 id="verify">Exit IP verification</h2>
      <p>Public-IP lookups run through Tor's SOCKS proxy, never directly. RouteRift asks multiple services and prefers the Tor Project's own check, which reports whether the address is a known exit.</p>

      <h2 id="dns">DNS and IPv6</h2>
      <p>DNS queries are compared between Tor's DNSPort and the system resolver; a leak is only asserted when both answered identically. IPv6 egress is actively tested, because Tor refuses IPv6 transport and any success is a leak.</p>

      <h2 id="diagnostics">Diagnostics</h2>
      <p>Process presence, ControlPort auth, bootstrap percent, SOCKS routing, exit IP, transport listeners, DNS, IPv6 and firewall state — each reported as PASS, WARN, FAIL, or SKIP with a reason.</p>

      <h2 id="cli">Interactive CLI</h2>
      <p>Six menu sections, arrow-key and number-key navigation, live status dots, elapsed timers on every operation, and a full result screen. A non-interactive mode drives the systemd timer through the same code path.</p>
    """,
    [
        ("routing", "System-wide routing"),
        ("manual", "Manual rotation"),
        ("auto", "Automatic rotation"),
        ("circuits", "Circuits"),
        ("verify", "Exit IP verification"),
        ("dns", "DNS & IPv6"),
        ("diagnostics", "Diagnostics"),
        ("cli", "Interactive CLI"),
    ],
)

PAGES["commands.html"] = (
    "Commands",
    "Every CLI command and menu action, with the guarantees behind each result.",
    """
      <h2 id="cli">Command line</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Command</th><th>What it does</th></tr></thead>
          <tbody>
            <tr><td><code>routerift</code></td><td>Launch the interactive terminal UI.</td></tr>
            <tr><td><code>routerift --version</code></td><td>Print the installed version.</td></tr>
            <tr><td><code>routerift status</code></td><td>One-shot routing and connection status.</td></tr>
            <tr><td><code>routerift rotate</code></td><td>Rotate the circuit and verify the exit IP.</td></tr>
            <tr><td><code>routerift rotate --non-interactive</code></td><td>Systemd mode; exits non-zero on failure.</td></tr>
            <tr><td><code>routerift health</code></td><td>Run the full health check.</td></tr>
            <tr><td><code>routerift menu &lt;id&gt;</code></td><td>Print a menu without the TUI.</td></tr>
            <tr><td><code>routerift config</code></td><td>Show the effective merged configuration.</td></tr>
            <tr><td><code>routerift diagnostics</code></td><td>Run diagnostics and export JSON.</td></tr>
          </tbody>
        </table>
      </div>

      <h2 id="menus">Interactive menus</h2>
      <h3>Connection Management</h3>
<pre><code>1. Start System-wide Tor Routing
2. Stop System-wide Tor Routing
3. Restart Tor Service
4. Check Connection Status
5. Verify Tor Connectivity
6. Check Network Routing
7. Restore Previous Network State
0. Back</code></pre>

      <h3>IP &amp; Circuit Management</h3>
<pre><code>1. Rotate Tor Circuit Now
2. Request NEWNYM
3. Check Current Exit IP
4. Compare Previous and Current IP
5. View Current Tor Status
6. View Circuit Information
7. View Rotation History
0. Back</code></pre>

      <h3>Automatic Rotation</h3>
<pre><code>1. Enable Automatic Rotation
2. Disable Automatic Rotation
3. Configure Rotation Interval
4. View Current Schedule
5. Start Rotation Scheduler
6. Stop Rotation Scheduler
7. View Rotation History
0. Back</code></pre>

      <h3>Network Diagnostics</h3>
<pre><code>1. Tor Service Health
2. SOCKS5 Proxy Test
3. DNS Leak Check
4. IPv6 Leak Check
5. Public IP Verification
6. Firewall Rule Verification
7. Complete System Health Check
0. Back</code></pre>

      <h3>Configuration &amp; Settings</h3>
<pre><code>1. Tor Configuration
2. Network Routing Configuration
3. Configure Rotation Interval
4. Configure Startup Behaviour
5. Configure Logging
6. View Application Version
7. Restore Default Application Settings
0. Back</code></pre>

      <h3>Logs &amp; Activity</h3>
<pre><code>1. View Application Logs
2. View Tor Service Logs
3. View Rotation History
4. View Installation History
5. Export Diagnostics
6. Clear Application Logs
0. Back</code></pre>

      <h2 id="keys">Key bindings</h2>
      <p><kbd>↑</kbd>/<kbd>↓</kbd> or <kbd>j</kbd>/<kbd>k</kbd> move, <kbd>Enter</kbd> selects, <kbd>Esc</kbd>/<kbd>Backspace</kbd> goes back, number keys jump directly to an item, <kbd>r</kbd> refreshes status, <kbd>q</kbd> quits.</p>
    """,
    [("cli", "Command line"), ("menus", "Interactive menus"), ("keys", "Key bindings")],
)

PAGES["installation.html"] = (
    "Installation",
    "Install RouteRift on Kali Linux with install.sh, and verify the result.",
    """
      <h2 id="requirements">Requirements</h2>
      <ul>
        <li>Kali Linux (primary target) or a Debian-family distribution.</li>
        <li>Tor with the ControlPort enabled — the installer writes a drop-in if none exists.</li>
        <li>nftables, iproute2, Python 3.11+ with venv support.</li>
        <li>Root for installation and for system-wide routing.</li>
      </ul>

      <h2 id="install">Install</h2>
<pre><code>git clone https://github.com/izynu/RouteRift
cd RouteRift
sudo ./install.sh</code></pre>
      <p>The installer runs nine steps: OS check, permissions and disk, dependency discovery, dependency install, application build (isolated venv under <code>/opt/routerift</code>), configuration, Tor drop-in, systemd timer, and validation. It is idempotent and rolls back on failure.</p>
      <div class="note">Flags: <code>--yes</code> non-interactive, <code>--no-deps</code> skip apt, <code>--prefix DIR</code>, <code>--dry-run</code>.</div>

      <h2 id="verify">Verify</h2>
<pre><code>routerift --version
routerift status
routerift health</code></pre>
      <p>A healthy install reports the ControlPort authenticated, bootstrap at 100%, and a SOCKS request that confirms a Tor exit.</p>

      <h2 id="paths">Installed paths</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Path</th><th>Purpose</th></tr></thead>
          <tbody>
            <tr><td><code>/opt/routerift</code></td><td>Application and virtual environment</td></tr>
            <tr><td><code>/usr/local/bin/routerift</code></td><td>CLI symlink</td></tr>
            <tr><td><code>/etc/routerift</code></td><td>Configuration (mode 0600)</td></tr>
            <tr><td><code>/var/lib/routerift</code></td><td>State and installation manifest</td></tr>
            <tr><td><code>/var/log/routerift</code></td><td>Logs</td></tr>
            <tr><td><code>/var/backups/routerift</code></td><td>Update backups</td></tr>
          </tbody>
        </table>
      </div>

      <h2 id="tor">Enabling the Tor ControlPort</h2>
      <p>If you manage Tor yourself, ensure these lines are present in your Tor configuration:</p>
<pre><code>ControlPort 127.0.0.1:9051
CookieAuthentication 1
TransPort 127.0.0.1:9040
DNSPort 127.0.0.1:5353</code></pre>
      <div class="note warn">Keep the ControlPort bound to localhost. Never expose it to a public interface.</div>

      <h2 id="update">Update and uninstall</h2>
<pre><code>sudo ./update.sh --check
sudo ./update.sh
sudo ./uninstall.sh --dry-run
sudo ./uninstall.sh --purge</code></pre>
      <p>The updater backs up, stages, validates and rolls back automatically. The uninstaller removes only manifest-owned files and never touches the system Tor package.</p>
    """,
    [("requirements", "Requirements"), ("install", "Install"), ("verify", "Verify"), ("paths", "Paths"), ("tor", "Tor ControlPort"), ("update", "Update & uninstall")],
)

PAGES["architecture.html"] = (
    "Architecture",
    "How RouteRift connects to Tor, rotates circuits and routes traffic.",
    """
      <h2 id="overview">Overview</h2>
      <p>RouteRift is a Python application built on Stem (ControlPort), Requests (SOCKS verification) and Textual (terminal UI). Each subsystem has one responsibility and one failure mode, and the operation layer composes them.</p>

      <h2 id="controlport">ControlPort</h2>
      <p>A single <code>TorController</code> authenticates with cookie auth, reads bootstrap state, enumerates circuits and sends signals. It never logs the cookie and reuses one authenticated connection.</p>

      <h2 id="socks">SOCKS and TransPort</h2>
      <p>Exit verification goes through SOCKS5 at <code>127.0.0.1:9050</code>. System-wide routing redirects to TransPort <code>9040</code> and DNSPort <code>5353</code> via nftables.</p>

      <h2 id="firewall">Firewall integration</h2>
      <p>RouteRift owns exactly one table, <code>inet routerift</code>. An egress chain redirects TCP and DNS; an intercept chain drops anything that is not going through Tor when the kill switch is on. The ruleset is generated by pure functions that the test suite asserts on, then applied atomically with <code>nft -f -</code>.</p>
      <div class="note danger">RouteRift never runs <code>nft flush ruleset</code>, <code>iptables -F</code> or any equivalent. It removes its own table and nothing else.</div>

      <h2 id="rotation">Rotation flow</h2>
      <p>Rotation is serialised by a lock and reports a typed outcome. A fresh SOCKS request is issued after NEWNYM because Tor only builds a new circuit when traffic needs one.</p>

      <h2 id="scheduling">Scheduling</h2>
      <p>On Kali, a systemd <code>.timer</code> runs <code>routerift rotate --non-interactive</code>. The scheduler state (interval, last run, last outcome, next run) persists to <code>/var/lib/routerift/schedule.json</code>.</p>

      <h2 id="layers">Layers</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Layer</th><th>Module</th><th>Responsibility</th></tr></thead>
          <tbody>
            <tr><td>UI</td><td><code>cli/tui.py</code></td><td>Textual screens, workers, modals</td></tr>
            <tr><td>Operations</td><td><code>cli/operations.py</code></td><td>Shared handlers, honest results</td></tr>
            <tr><td>Domain</td><td><code>circuit</code>, <code>verification</code>, <code>network</code>, <code>diagnostics</code></td><td>Rotation, IP checks, firewall, health</td></tr>
            <tr><td>Control</td><td><code>controller</code></td><td>ControlPort connection and signals</td></tr>
            <tr><td>Plumbing</td><td><code>configuration</code>, <code>logging</code>, <code>system</code>, <code>scheduler</code></td><td>Config, logs, services, timers</td></tr>
          </tbody>
        </table>
      </div>
    """,
    [("overview", "Overview"), ("controlport", "ControlPort"), ("socks", "SOCKS & TransPort"), ("firewall", "Firewall"), ("rotation", "Rotation flow"), ("scheduling", "Scheduling"), ("layers", "Layers")],
)

PAGES["configuration.html"] = (
    "Configuration",
    "Configuration files, scheduler settings, Tor authentication and logging.",
    """
      <h2 id="files">Files</h2>
      <p>Settings merge from built-in defaults, then <code>/etc/routerift/*.toml</code>, then your user file. Unknown keys are rejected so a typo fails loudly.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>File</th><th>Controls</th></tr></thead>
          <tbody>
            <tr><td><code>app.toml</code></td><td>UI, reduced motion, log level, history, timeouts, verification services</td></tr>
            <tr><td><code>tor.toml</code></td><td>ControlPort, SOCKS, TransPort, DNSPort, cookie path</td></tr>
            <tr><td><code>network.toml</code></td><td>Excluded subnets, IPv6 mode, kill switch, firewall table</td></tr>
          </tbody>
        </table>
      </div>

      <h2 id="app">app.toml</h2>
<pre><code>reduced_motion = false
animations = true
log_level = "info"
history_size = 200
exit_ip_cache_seconds = 20
request_timeout_seconds = 8
verify_services = [
  "https://check.torproject.org/api/ip",
  "https://api.ipify.org",
  "https://icanhazip.com",
]</code></pre>

      <h2 id="tor">tor.toml</h2>
<pre><code>control_host = "127.0.0.1"
control_port = 9051
socks_host = "127.0.0.1"
socks_port = 9050
trans_port = 9040
dns_port = 5353
cookie_path = "/run/tor/control.authcookie"
service_name = "tor"</code></pre>

      <h2 id="network">network.toml</h2>
<pre><code>exclude_subnets = ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
exclude_lan = true
ipv6_mode = "block"
kill_switch = true
dns_leak_protection = true
firewall_table = "routerift"</code></pre>
      <div class="note warn"><code>ipv6_mode = "block"</code> drops IPv6 at the firewall. <code>"disable"</code> turns IPv6 off at the kernel. <code>"ignore"</code> is an explicit opt-out that lets IPv6 through — only use it if you have another control in place.</div>

      <h2 id="scheduler">Scheduler</h2>
      <p>Set the interval in the UI or with <code>routerift</code>, in the form <code>90s</code>, <code>15m</code> or <code>2h</code>, within 60s–24h. State is stored at <code>/var/lib/routerift/schedule.json</code>.</p>

      <h2 id="logging">Logging</h2>
      <p>The application log lives at <code>/var/log/routerift/routerift.log</code>. Installer, updater and uninstaller logs sit alongside it. Log level is set in <code>app.toml</code>.</p>

      <h2 id="permissions">Permissions</h2>
      <p>Configuration files are written with mode <code>0600</code>; the config, data and log directories with mode <code>0750</code>.</p>
    """,
    [("files", "Files"), ("app", "app.toml"), ("tor", "tor.toml"), ("network", "network.toml"), ("scheduler", "Scheduler"), ("logging", "Logging"), ("permissions", "Permissions")],
)

PAGES["troubleshooting.html"] = (
    "Troubleshooting",
    "Real failure modes, what they mean, and how to fix them.",
    """
      <h2 id="controlport">ControlPort unreachable</h2>
      <p><strong>Symptom:</strong> <span class="pill err">ControlPort ... closed</span> or <code>TorUnavailable</code>.</p>
      <p><strong>Cause:</strong> Tor is not running, or no ControlPort is configured.</p>
<pre><code>systemctl status tor
ss -ltnp | grep 9051</code></pre>
      <p>Add a ControlPort to your Tor config or let <code>install.sh</code> write the RouteRift drop-in, then restart Tor.</p>

      <h2 id="auth">Authentication failed</h2>
      <p><strong>Cause:</strong> cookie file missing or unreadable by your user.</p>
      <p>RouteRift tries <code>/run/tor/control.authcookie</code> and the data-directory cookie. Run as a user in the <code>debian-tor</code> group, or from a root shell, for the ControlPort.</p>

      <h2 id="ratelimit">Rate-limited NEWNYM</h2>
      <p><strong>Symptom:</strong> <span class="pill warn">RATE_LIMITED</span>.</p>
      <p>Tor limits NEWNYM. RouteRift enforces a 10-second cooldown and surfaces the retry window. This is Tor working correctly, not a RouteRift error.</p>

      <h2 id="sameexit">Same exit after rotation</h2>
      <p><strong>Symptom:</strong> <span class="pill warn">SAME_EXIT</span>.</p>
      <p>A new circuit can still share the previous exit. Rotate again, or accept the result — RouteRift will never claim a change it did not observe.</p>

      <h2 id="routing">Routing will not start</h2>
      <p>Preflight requires root, a running Tor, and listeners on TransPort and DNSPort. Check the exact problem in the result fields, then confirm:</p>
<pre><code>ss -ltnup | grep -E '9040|5353'</code></pre>

      <h2 id="dns">DNS leak reported "inconclusive"</h2>
      <p>This means Tor's DNSPort did not answer. Enable <code>DNSPort</code> in Tor and re-run the check.</p>

      <h2 id="apt">apt is broken</h2>
      <p>If <code>apt-get</code> reports unmet dependencies unrelated to RouteRift, fix the base system first (<code>apt --fix-broken install</code>) — the installer will not force it.</p>

      <h2 id="logs">Where to look</h2>
      <ul>
        <li><code>/var/log/routerift/routerift.log</code> — application</li>
        <li><code>/var/log/routerift/install.log</code> — installer</li>
        <li><code>journalctl -u tor</code> — Tor</li>
      </ul>
    """,
    [("controlport", "ControlPort"), ("auth", "Authentication"), ("ratelimit", "Rate limit"), ("sameexit", "Same exit"), ("routing", "Routing"), ("dns", "DNS"), ("apt", "apt"), ("logs", "Logs")],
)

PAGES["changelog.html"] = (
    "Changelog",
    "Release history for RouteRift.",
    """
      <h2 id="v1-0-0">1.0.0 — 2026-12-13</h2>
      <ul>
        <li>Initial release.</li>
        <li>Interactive Textual terminal UI with six menu sections and live status.</li>
        <li>Verified circuit rotation: NEWNYM, new-circuit detection, exit-IP confirmation.</li>
        <li>Automatic rotation with systemd timer and in-process fallback.</li>
        <li>Fail-closed system-wide routing via a dedicated nftables table.</li>
        <li>Health, SOCKS, DNS-leak and IPv6-leak diagnostics with honest statuses.</li>
        <li>install.sh, update.sh and uninstall.sh with shared visual language and safety guards.</li>
        <li>Unit, integration, security and shell test suites.</li>
        <li>Multi-page Liquid Glass documentation site.</li>
      </ul>
      <div class="note">Nothing is published to PyPI or released as a binary yet; install from the repository.</div>
    """,
    [("v1-0-0", "1.0.0")],
)

for filename, (title, description, body, doc_nav) in PAGES.items():
    html = shell(filename, title, description, body, doc_nav)
    (HERE / filename).write_text(html, encoding="utf-8")
    print(f"wrote {filename}")

print("done")
