"""Interactive Textual application for RouteRift.

Layout:
  header      ── title + clock
  body        ── status panel (left) | menu panel (right)
  activity    ── streaming operation log
  footer      ── key hints

Operations run in a Textual worker so the UI never freezes; progress streams
back as step updates and the result is shown in a modal.
"""

from __future__ import annotations

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.events import Key
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Label, RichLog, Static

from routerift import __app_name__, __version__
from routerift.cli import menus
from routerift.cli.operations import OpResult, Session, build_session, run_action
from routerift.cli.theme import COLORS, ROUTERIFT_THEME, banner, status_dot


class StatusPanel(Static):
    """Live service/routing/Tor/exit summary, updated in place."""

    def __init__(self, session: Session) -> None:
        super().__init__(id="status-panel")
        self.session = session
        self.service_state = "UNKNOWN"
        self.routing_state = "UNKNOWN"
        self.tor_state = "UNKNOWN"
        self.exit_ip = "checking…"
        self.rotation = "idle"

    def render(self) -> Text:
        text = banner()
        text.append("\n\n")
        rows = [
            ("SERVICE", self.service_state),
            ("ROUTING", self.routing_state),
            ("TOR", self.tor_state),
            ("EXIT IP", self.exit_ip),
            ("ROTATION", self.rotation),
        ]
        for label, value in rows:
            text.append(f"  {label:<10}", style=f"bold {COLORS['dim']}")
            if value in {"RUNNING", "ACTIVE", "CONNECTED", "PASS"}:
                text.append_text(status_dot(value))
            elif value in {"FAILED", "TOR_DISCONNECTED", "ERROR"}:
                text.append_text(status_dot("FAILED"))
            elif str(value).upper() == "KILL_SWITCH":
                text.append_text(status_dot(value))
            else:
                text.append(str(value), style=COLORS["text"])
            text.append("\n")
        text.append(f"\n  {__app_name__} v{__version__}", style=COLORS["dim"])
        return text


class MenuPanel(VerticalScroll):
    """Numbered menu. Rebuilds its children via ``recompose`` on menu change."""

    def __init__(self, on_choose) -> None:
        super().__init__(id="menu-panel")
        self.menu_id = "main"
        self.on_choose = on_choose
        self.selected = 0

    def compose(self) -> ComposeResult:
        menu = menus.get_menu(self.menu_id)
        yield Label(Text(menu.title, style=f"bold {COLORS['primary']}"), classes="menu-title")
        if menu.subtitle:
            yield Label(Text(menu.subtitle, style=f"italic {COLORS['secondary']}"), classes="menu-subtitle")
        for idx, item in enumerate(menu.items):
            label = Text()
            label.append(f" {item.key}  ", style=f"bold {COLORS['secondary']}")
            label.append(item.label, style=COLORS["text"])
            classes = "menu-row selected" if idx == self.selected else "menu-row"
            yield Label(label, classes=classes, id=f"row-{idx}")

    async def load(self, menu_id: str) -> None:
        self.menu_id = menu_id
        self.selected = 0
        await self.recompose()

    def _refresh_highlight(self) -> None:
        for idx, row in enumerate(self.query(".menu-row")):
            if idx == self.selected:
                row.add_class("selected")
            else:
                row.remove_class("selected")

    def move(self, delta: int) -> None:
        menu = menus.get_menu(self.menu_id)
        if not menu.items:
            return
        self.selected = (self.selected + delta) % len(menu.items)
        self._refresh_highlight()

    def choose_current(self) -> None:
        menu = menus.get_menu(self.menu_id)
        if not menu.items:
            return
        item = menu.items[min(self.selected, len(menu.items) - 1)]
        self.on_choose(item.action)

    def choose_key(self, key: str) -> bool:
        menu = menus.get_menu(self.menu_id)
        for idx, item in enumerate(menu.items):
            if item.key == key:
                self.selected = idx
                self._refresh_highlight()
                self.on_choose(item.action)
                return True
        return False


class ResultModal(ModalScreen[None]):
    """Full operation report. Any of esc/enter/q/space closes it."""

    def __init__(self, result: OpResult) -> None:
        super().__init__()
        self.result = result

    def compose(self) -> ComposeResult:
        colour = COLORS["success"] if self.result.success else COLORS["error"]
        word = "SUCCESS" if self.result.success else "FAILED"
        with VerticalScroll(id="result-box"):
            yield Label(Text(f"{self.result.title}  [{word}]", style=f"bold {colour}"), classes="result-title")
            yield RichLog(id="result-log", wrap=True, markup=True)
            yield Label(Text("esc / enter to close", style=COLORS["dim"]), classes="result-hint")

    def on_mount(self) -> None:
        log = self.query_one("#result-log", RichLog)
        for line in self.result.as_text().splitlines():
            log.write(line)

    def on_key(self, event: Key) -> None:
        if event.key in {"escape", "enter", "q", "space"}:
            event.stop()
            self.dismiss(None)


class RouteRiftApp(App):
    CSS = f"""
    Screen {{ background: {COLORS['bg']}; color: {COLORS['text']}; }}
    #body {{ height: 1fr; }}
    #status-panel {{
        width: 42; min-width: 34; border: round {COLORS['border']};
        padding: 1 2; background: {COLORS['surface']};
    }}
    #menu-panel {{
        width: 1fr; border: round {COLORS['border']};
        padding: 1 2; background: {COLORS['surface_alt']};
    }}
    .menu-title {{ text-style: bold; color: {COLORS['primary']}; padding-bottom: 1; }}
    .menu-subtitle {{ color: {COLORS['secondary']}; padding-bottom: 1; }}
    .menu-row {{ padding: 0 1; }}
    .menu-row.selected {{
        background: {COLORS['primary']} 22%; color: {COLORS['primary']}; text-style: bold;
    }}
    #activity {{
        height: 9; border: round {COLORS['border']};
        background: {COLORS['surface']}; padding: 0 1;
    }}
    #result-box {{
        width: 92%; max-width: 110; height: 82%;
        border: round {COLORS['primary']}; background: {COLORS['surface']}; padding: 1 2;
    }}
    .result-title {{ padding-bottom: 1; }}
    .result-hint {{ padding-top: 1; }}
    """

    BINDINGS = [
        Binding("up,k", "move(-1)", "up", show=True, priority=True),
        Binding("down,j", "move(1)", "down", show=True, priority=True),
        Binding("enter", "choose", "select", show=True, priority=True),
        Binding("escape", "back", "back", show=True, priority=True),
        Binding("backspace", "back", "back", show=False, priority=True),
        Binding("q", "quit", "quit", show=False, priority=True),
        Binding("r", "refresh_status", "refresh", show=True, priority=True),
        *[Binding(str(n), f"key('{n}')", str(n), show=False, priority=True) for n in range(10)],
    ]

    def __init__(self, session: Session | None = None, reduced_motion: bool | None = None) -> None:
        super().__init__()
        self.session = session or build_session()
        self.menu_stack = ["main"]
        self.reduced_motion = (
            reduced_motion if reduced_motion is not None else self.session.settings.app.reduced_motion
        )
        self._busy = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="body"):
            yield StatusPanel(self.session)
            yield MenuPanel(self.dispatch_action)
        yield RichLog(id="activity", wrap=True, markup=True)

    def on_mount(self) -> None:
        self.register_theme(ROUTERIFT_THEME)
        self.theme = "routerift"
        self.title = __app_name__
        self.sub_title = "Tor network controller"
        self.set_interval(15.0, self.refresh_status)
        self.call_later(self.refresh_status)

    @property
    def status_panel(self) -> StatusPanel:
        return self.query_one(StatusPanel)

    @property
    def menu_panel(self) -> MenuPanel:
        return self.query_one(MenuPanel)

    # -- status ---------------------------------------------------------
    @work(exclusive=True, thread=True)
    def refresh_status(self) -> None:
        panel = self.status_panel
        try:
            from routerift.system import service_active

            panel.service_state = "RUNNING" if service_active(self.session.settings.tor.service_name) else "STOPPED"
        except Exception:
            panel.service_state = "UNKNOWN"
        try:
            routing = self.session.routing
            if routing is None:
                from routerift.network.routing import NetworkManager, build_profile

                routing = NetworkManager(
                    self.session.controller,
                    self.session.verifier,
                    build_profile(self.session.settings),
                    profile_table=self.session.settings.network.firewall_table,
                )
                self.session.routing = routing
            panel.routing_state = routing.status().state.value
        except Exception:
            panel.routing_state = "ERROR"
        try:
            panel.tor_state = "CONNECTED" if self.session.controller.is_reachable() else "DISCONNECTED"
        except Exception:
            panel.tor_state = "UNKNOWN"
        probe = self.session.verifier.probe()
        panel.exit_ip = probe.ip or "unavailable"
        panel.rotation = "running" if self.session.manager.busy else ("auto" if self.session.rotator.state.enabled else "idle")
        self.call_from_thread(panel.refresh)

    # -- navigation -----------------------------------------------------
    def action_move(self, delta: int) -> None:
        if isinstance(self.screen, ResultModal):
            return
        self.menu_panel.move(int(delta))

    def action_back(self) -> None:
        if isinstance(self.screen, ResultModal):
            self.pop_screen()
            return
        if len(self.menu_stack) > 1:
            self.menu_stack.pop()
            self.run_worker(self.menu_panel.load(self.menu_stack[-1]))
            self.sub_title = menus.get_menu(self.menu_stack[-1]).title.title()
        else:
            self.refresh_status()

    def action_choose(self) -> None:
        if isinstance(self.screen, ResultModal):
            self.pop_screen()
            return
        self.menu_panel.choose_current()

    def action_key(self, key: str) -> None:
        if isinstance(self.screen, ResultModal):
            return
        self.menu_panel.choose_key(key)

    def action_refresh_status(self) -> None:
        self.refresh_status()

    def action_quit(self) -> None:  # type: ignore[override]
        self.exit()

    # -- dispatching ----------------------------------------------------
    def dispatch_action(self, action: str) -> None:
        kind, arg = menus.resolve_action(action)
        if kind == "menu":
            if arg and arg in menus.MENUS:
                self.menu_stack.append(arg)
                self.run_worker(self.menu_panel.load(arg))
                self.sub_title = menus.get_menu(arg).title.title()
            return
        if kind == "app" and arg == "quit":
            self.exit()
            return
        self._start_operation(action)

    def _activity(self, message: str, level: str = "info") -> None:
        try:
            log = self.query_one("#activity", RichLog)
        except Exception:
            return
        colour = {"info": COLORS["text"], "ok": COLORS["success"], "warn": COLORS["warning"], "error": COLORS["error"]}.get(level, COLORS["text"])
        log.write(Text(message, style=colour))

    def _start_operation(self, action: str) -> None:
        if self._busy:
            self._activity("an operation is already running", "warn")
            return
        self._busy = True
        self._activity(f"→ {action}", "info")
        self.run_operation(action)

    @work(exclusive=True, thread=True)
    def run_operation(self, action: str) -> None:
        def on_step(steps) -> None:
            done = sum(1 for s in steps if s.status in {"DONE", "FAILED"})
            current = steps[-1].label if steps else ""
            self.call_from_thread(self._activity, f"  [{done}/{len(steps)}] {current}", "info")

        result = run_action(action, self.session, on_step=on_step)
        self.call_from_thread(self._finish_operation, result)

    def _finish_operation(self, result: OpResult) -> None:
        self._busy = False
        level = "ok" if result.success else "error"
        self._activity(f"← {result.title}: {'SUCCESS' if result.success else 'FAILED'} ({result.elapsed:.2f}s) — {result.summary}", level)
        self.run_worker(self._show_result(result), group="modal", exit_on_error=True)
        self.refresh_status()

    async def _show_result(self, result: OpResult) -> None:
        await self.push_screen(ResultModal(result))
