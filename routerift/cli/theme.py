"""RouteRift Textual theme — charcoal/midnight with cyan-violet accents.

Kept deliberately restrained: a dark technical surface, one accent per state.
All colours are defined once here so the widgets stay consistent.
"""

from __future__ import annotations

from rich.style import Style
from rich.text import Text
from textual.theme import Theme

# Palette (also mirrored in website/css/liquid-glass.css)
COLORS = {
    "bg": "#0e1116",
    "surface": "#151a21",
    "surface_alt": "#1b222b",
    "border": "#2a3441",
    "text": "#e6edf3",
    "dim": "#8b98a5",
    "primary": "#22d3ee",   # cyan
    "secondary": "#a78bfa", # violet
    "success": "#34d399",
    "warning": "#fbbf24",
    "error": "#f87171",
    "blue": "#60a5fa",
}

ROUTERIFT_THEME = Theme(
    name="routerift",
    primary=COLORS["primary"],
    secondary=COLORS["secondary"],
    accent=COLORS["primary"],
    foreground=COLORS["text"],
    background=COLORS["bg"],
    success=COLORS["success"],
    warning=COLORS["warning"],
    error=COLORS["error"],
    surface=COLORS["surface"],
    panel=COLORS["surface_alt"],
    dark=True,
)


def banner() -> Text:
    art = r"""
 ____             _         ____  _  __ _
|  _ \ ___  _   _| |_ ___  |  _ \(_)/ _| |_
| |_) / _ \| | | | __/ _ \ | |_) | | |_| __|
|  _ < (_) | |_| | ||  __/ |  _ <| |  _| |_
|_| \_\___/ \__,_|\__\___| |_| \_\_|_|  \__|
"""
    text = Text()
    text.append(art.strip("\n"), style=f"bold {COLORS['primary']}")
    text.append("\n")
    text.append("  Shift Circuits. Control Routes.", style=f"italic {COLORS['secondary']}")
    return text


def status_dot(state: str) -> Text:
    colour = {
        "ACTIVE": COLORS["success"],
        "RUNNING": COLORS["success"],
        "CONNECTED": COLORS["success"],
        "PASS": COLORS["success"],
        "INACTIVE": COLORS["dim"],
        "PENDING": COLORS["warning"],
        "WARN": COLORS["warning"],
        "ERROR": COLORS["error"],
        "FAILED": COLORS["error"],
        "FAIL": COLORS["error"],
        "TOR_DISCONNECTED": COLORS["error"],
        "KILL_SWITCH": COLORS["warning"],
        "UNKNOWN": COLORS["dim"],
    }.get(state.upper(), COLORS["dim"])
    dot = Text("●", style=f"bold {colour}")
    label = Text(f" {state}", style=colour)
    return dot + label
