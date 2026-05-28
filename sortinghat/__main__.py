"""
CLI entry: python -m sortinghat

Examples:
  python -m sortinghat organize ~/Downloads ~/Sorted --dry-run
  python -m sortinghat organize ./in ./out -m file_type -m date
  python -m sortinghat undo --dest ~/Sorted
  python -m sortinghat rules
"""

from __future__ import annotations

import argparse
import logging
import sys

from sortinghat import __version__
from sortinghat.cli.commands import MODE_CHOICES, cmd_doctor, cmd_organize, cmd_rules, cmd_undo


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortinghat",
        description="SortingHat — local offline file organizer (Windows / Linux / synced mobile files)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    org = sub.add_parser(
        "organize",
        help="Scan source and move or preview files under destination",
    )
    org.add_argument("source", help="Folder to organize")
    org.add_argument("dest", help="Destination root for sorted folders")
    org.add_argument(
        "-m",
        "--mode",
        action="append",
        dest="modes",
        choices=MODE_CHOICES,
        help="Organization mode (repeatable). Default: file_type",
    )
    org.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview only; do not move files",
    )
    org.add_argument(
        "--no-recurse",
        action="store_true",
        help="Do not scan subdirectories",
    )
    org.add_argument(
        "--skip-semantic-mb",
        type=int,
        default=25,
        metavar="MB",
        help="Skip semantic analysis above this size (default: 25)",
    )
    org.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel scan workers (default: 4)",
    )
    org.add_argument(
        "--rules",
        metavar="PATH",
        help="Custom rules.json path",
    )
    org.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    org.add_argument("--quiet", action="store_true", help="Summary line only")
    org.set_defaults(func=cmd_organize)

    undo = sub.add_parser("undo", help="Restore files from a move log")
    undo.add_argument("--log", metavar="PATH", help="Path to move_log_*.json")
    undo.add_argument(
        "--dest",
        metavar="PATH",
        help="Destination root; uses latest log under sortinghat_logs/",
    )
    undo.set_defaults(func=cmd_undo)

    sub.add_parser("doctor", help="Check Python dependencies for AI / document parsing").set_defaults(
        func=cmd_doctor
    )

    rules = sub.add_parser("rules", help="Show extension → category mappings")
    rules.add_argument("--rules", metavar="PATH", help="Custom rules.json path")
    rules.add_argument("--json", action="store_true")
    rules.set_defaults(func=cmd_rules)

    gui = sub.add_parser("gui", help="Launch the PySide6 desktop app")
    gui.set_defaults(func=_cmd_gui)

    return parser


def _cmd_gui(_args) -> int:
    try:
        from sortinghat.gui.app import main as gui_main
    except ImportError as exc:
        print(
            "GUI dependencies missing. Install with: pip install -r requirements-gui.txt",
            file=sys.stderr,
        )
        print(exc, file=sys.stderr)
        return 1
    return gui_main()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )

    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
