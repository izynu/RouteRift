"""Menu model — declarative so menus, the CLI text mode and docs stay in sync.

Each item has a stable id, a label, and an action key handled by the app.
Submenus reference each other by id, which makes navigation and the
non-interactive ``routerift menu`` fallback share one source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CONNECTIONS = "connections"
IP_CIRCUIT = "ip-circuit"
AUTO_ROTATION = "auto-rotation"
DIAGNOSTICS = "diagnostics"
CONFIGURATION = "configuration"
LOGS = "logs"


@dataclass(frozen=True)
class MenuItem:
    key: str          # number key as a string, "0" for back/exit
    label: str
    action: str       # action id dispatched by the app
    detail: str = ""


@dataclass
class Menu:
    id: str
    title: str
    subtitle: str = ""
    items: list[MenuItem] = field(default_factory=list)


MAIN_MENU = Menu(
    id="main",
    title="MAIN MENU",
    subtitle="RouteRift Network Control",
    items=[
        MenuItem("1", "Connection Management", "menu:connections"),
        MenuItem("2", "IP & Circuit Management", "menu:ip-circuit"),
        MenuItem("3", "Automatic Rotation", "menu:auto-rotation"),
        MenuItem("4", "Network Diagnostics", "menu:diagnostics"),
        MenuItem("5", "Configuration & Settings", "menu:configuration"),
        MenuItem("6", "Logs & Activity", "menu:logs"),
        MenuItem("0", "Exit", "app:quit"),
    ],
)

MENUS: dict[str, Menu] = {
    "main": MAIN_MENU,
    CONNECTIONS: Menu(
        id=CONNECTIONS,
        title="CONNECTION MANAGEMENT",
        items=[
            MenuItem("1", "Start System-wide Tor Routing", "routing:start"),
            MenuItem("2", "Stop System-wide Tor Routing", "routing:stop"),
            MenuItem("3", "Restart Tor Service", "tor:restart"),
            MenuItem("4", "Check Connection Status", "conn:status"),
            MenuItem("5", "Verify Tor Connectivity", "conn:verify"),
            MenuItem("6", "Check Network Routing", "conn:routing"),
            MenuItem("7", "Restore Previous Network State", "routing:restore"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
    IP_CIRCUIT: Menu(
        id=IP_CIRCUIT,
        title="IP & CIRCUIT MANAGEMENT",
        items=[
            MenuItem("1", "Rotate Tor Circuit Now", "circuit:rotate"),
            MenuItem("2", "Request NEWNYM", "circuit:newnym"),
            MenuItem("3", "Check Current Exit IP", "circuit:exit-ip"),
            MenuItem("4", "Compare Previous and Current IP", "circuit:compare"),
            MenuItem("5", "View Current Tor Status", "circuit:status"),
            MenuItem("6", "View Circuit Information", "circuit:info"),
            MenuItem("7", "View Rotation History", "circuit:history"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
    AUTO_ROTATION: Menu(
        id=AUTO_ROTATION,
        title="AUTOMATIC ROTATION",
        items=[
            MenuItem("1", "Enable Automatic Rotation", "auto:enable"),
            MenuItem("2", "Disable Automatic Rotation", "auto:disable"),
            MenuItem("3", "Configure Rotation Interval", "auto:interval"),
            MenuItem("4", "View Current Schedule", "auto:schedule"),
            MenuItem("5", "Start Rotation Scheduler", "auto:start"),
            MenuItem("6", "Stop Rotation Scheduler", "auto:stop"),
            MenuItem("7", "View Rotation History", "circuit:history"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
    DIAGNOSTICS: Menu(
        id=DIAGNOSTICS,
        title="NETWORK DIAGNOSTICS",
        items=[
            MenuItem("1", "Tor Service Health", "diag:health"),
            MenuItem("2", "SOCKS5 Proxy Test", "diag:socks"),
            MenuItem("3", "DNS Leak Check", "diag:dns"),
            MenuItem("4", "IPv6 Leak Check", "diag:ipv6"),
            MenuItem("5", "Public IP Verification", "diag:ip"),
            MenuItem("6", "Firewall Rule Verification", "diag:firewall"),
            MenuItem("7", "Complete System Health Check", "diag:complete"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
    CONFIGURATION: Menu(
        id=CONFIGURATION,
        title="CONFIGURATION & SETTINGS",
        items=[
            MenuItem("1", "Tor Configuration", "config:tor"),
            MenuItem("2", "Network Routing Configuration", "config:network"),
            MenuItem("3", "Configure Rotation Interval", "auto:interval"),
            MenuItem("4", "Configure Startup Behaviour", "config:startup"),
            MenuItem("5", "Configure Logging", "config:logging"),
            MenuItem("6", "View Application Version", "config:version"),
            MenuItem("7", "Restore Default Application Settings", "config:defaults"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
    LOGS: Menu(
        id=LOGS,
        title="LOGS & ACTIVITY",
        items=[
            MenuItem("1", "View Application Logs", "logs:app"),
            MenuItem("2", "View Tor Service Logs", "logs:tor"),
            MenuItem("3", "View Rotation History", "circuit:history"),
            MenuItem("4", "View Installation History", "logs:install"),
            MenuItem("5", "Export Diagnostics", "logs:export"),
            MenuItem("6", "Clear Application Logs", "logs:clear"),
            MenuItem("0", "Back", "menu:main"),
        ],
    ),
}


def get_menu(menu_id: str) -> Menu:
    return MENUS.get(menu_id, MAIN_MENU)


def resolve_action(action: str) -> tuple[str, str | None]:
    """Split ``"menu:connections"`` into ("menu", "connections")."""
    if ":" in action:
        kind, _, arg = action.partition(":")
        return kind, arg
    return action, None


def menu_text(menu_id: str) -> str:
    """Plain-text rendering used by ``routerift menu`` (no TUI)."""
    menu = get_menu(menu_id)
    lines = [menu.title]
    if menu.subtitle:
        lines.append(menu.subtitle)
    lines.append("")
    for item in menu.items:
        lines.append(f"  {item.key}. {item.label}")
    return "\n".join(lines)
