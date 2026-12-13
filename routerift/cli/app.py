"""RouteRift command-line entry point.

  routerift                     interactive TUI
  routerift --version           print version
  routerift status              one-shot status summary
  routerift rotate              rotate the circuit (verified)
  routerift rotate --non-interactive   used by the systemd timer
  routerift health              full health check
  routerift menu [id]           print a menu without the TUI
  routerift config              show effective config
  routerift install / uninstall delegated to the shell scripts

Everything that mutates state prints an honest OpResult; nothing is claimed
unless the underlying operation actually confirmed it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from routerift import __app_name__, __tagline__, __version__


def _no_color() -> bool:
    return os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty()


def _print(text: str) -> None:
    print(text)


def cmd_version(_args: argparse.Namespace) -> int:
    _print(f"{__app_name__} {__version__} — {__tagline__}")
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    from routerift.cli.operations import build_session, run_action

    session = build_session()
    result = run_action("conn:status", session)
    _print(result.as_text())
    return 0 if result.success else 2


def cmd_rotate(args: argparse.Namespace) -> int:
    from routerift.cli.operations import build_session, run_action

    session = build_session()
    result = run_action("circuit:rotate", session)
    if args.json:
        _print(json.dumps({"success": result.success, "summary": result.summary, "fields": result.fields}))
    else:
        _print(result.as_text())
    if args.non_interactive:
        # Timers must exit non-zero on failure so systemd records the failure.
        return 0 if result.success else 1
    return 0 if result.success else 2


def cmd_health(_args: argparse.Namespace) -> int:
    from routerift.cli.operations import build_session, run_action

    session = build_session()
    result = run_action("diag:complete", session)
    _print(result.as_text())
    return 0 if result.success else 2


def cmd_menu(args: argparse.Namespace) -> int:
    from routerift.cli import menus

    _print(menus.menu_text(args.menu_id or "main"))
    return 0


def cmd_config(_args: argparse.Namespace) -> int:
    from routerift.configuration import load

    settings = load()
    _print(f"# effective configuration (sources: {settings.sources})")
    for section, obj in (("app", settings.app), ("tor", settings.tor), ("network", settings.network)):
        _print(f"\n[{section}]")
        for key, value in vars(obj).items():
            _print(f"  {key} = {value!r}")
    return 0


def cmd_diagnostics(args: argparse.Namespace) -> int:
    from routerift.cli.operations import build_session, run_action

    session = build_session()
    out_dir = Path(args.output_dir) if args.output_dir else session.settings.paths.log_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "diagnostics-export.json"
    result = run_action("diag:complete", session)
    payload = {
        "success": result.success,
        "summary": result.summary,
        "lines": result.lines,
        "elapsed": result.elapsed,
    }
    target.write_text(json.dumps(payload, indent=2))
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    _print(result.as_text())
    _print(f"\nwrote {target}")
    return 0 if result.success else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="routerift",
        description=f"{__app_name__} — {__tagline__}",
    )
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--no-tui", action="store_true", help="deprecated alias for `menu`")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="show current connection/routing status")
    rotate = sub.add_parser("rotate", help="rotate the Tor circuit and verify the exit IP")
    rotate.add_argument("--non-interactive", action="store_true", help="systemd mode; exit 1 on failure")
    rotate.add_argument("--json", action="store_true", help="emit JSON")
    sub.add_parser("health", help="run the full health check")
    menu = sub.add_parser("menu", help="print a menu (no TUI)")
    menu.add_argument("menu_id", nargs="?", default="main")
    sub.add_parser("config", help="show effective configuration")
    diag = sub.add_parser("diagnostics", help="run diagnostics and export JSON")
    diag.add_argument("--output-dir", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        return cmd_version(args)

    handlers = {
        "status": cmd_status,
        "rotate": cmd_rotate,
        "health": cmd_health,
        "menu": cmd_menu,
        "config": cmd_config,
        "diagnostics": cmd_diagnostics,
    }

    if args.command in handlers:
        return handlers[args.command](args)

    if args.no_tui:
        return cmd_menu(argparse.Namespace(menu_id="main"))

    # Default: launch the interactive TUI.
    try:
        from routerift.cli.tui import RouteRiftApp
    except ImportError as exc:  # textual missing
        print(f"TUI unavailable ({exc}). Try `routerift menu` or `routerift status`.", file=sys.stderr)
        return 1
    app = RouteRiftApp()
    app.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
