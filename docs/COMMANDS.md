# Commands

## CLI

| Command | Description |
|---------|-------------|
| `routerift` | Launch the interactive TUI |
| `routerift --version` | Print the version |
| `routerift status` | One-shot routing/connection status |
| `routerift rotate` | Rotate the circuit and verify the exit IP |
| `routerift rotate --non-interactive` | systemd mode; exit 1 on failure |
| `routerift health` | Full health check |
| `routerift menu <id>` | Print a menu without the TUI |
| `routerift config` | Show effective merged configuration |
| `routerift diagnostics [--output-dir D]` | Run diagnostics, export JSON |

## Menu sections

Every section is reachable from the TUI by number key or by walking the list.

### 1 — Connection Management
1. Start System-wide Tor Routing
2. Stop System-wide Tor Routing
3. Restart Tor Service
4. Check Connection Status
5. Verify Tor Connectivity
6. Check Network Routing
7. Restore Previous Network State
0. Back

### 2 — IP & Circuit Management
1. Rotate Tor Circuit Now
2. Request NEWNYM
3. Check Current Exit IP
4. Compare Previous and Current IP
5. View Current Tor Status
6. View Circuit Information
7. View Rotation History

### 3 — Automatic Rotation
1. Enable Automatic Rotation
2. Disable Automatic Rotation
3. Configure Rotation Interval
4. View Current Schedule
5. Start Rotation Scheduler
6. Stop Rotation Scheduler
7. View Rotation History

### 4 — Network Diagnostics
1. Tor Service Health
2. SOCKS5 Proxy Test
3. DNS Leak Check
4. IPv6 Leak Check
5. Public IP Verification
6. Firewall Rule Verification
7. Complete System Health Check

### 5 — Configuration & Settings
1. Tor Configuration
2. Network Routing Configuration
3. Configure Rotation Interval
4. Configure Startup Behaviour
5. Configure Logging
6. View Application Version
7. Restore Default Application Settings

### 6 — Logs & Activity
1. View Application Logs
2. View Tor Service Logs
3. View Rotation History
4. View Installation History
5. Export Diagnostics
6. Clear Application Logs

## Key bindings

| Key | Action |
|-----|--------|
| `↑`/`k`, `↓`/`j` | Move selection |
| `Enter` | Select / dismiss result |
| `Esc`, `Backspace` | Back / dismiss |
| `0-9` | Jump to item by number |
| `r` | Refresh status |
| `q` | Quit |
