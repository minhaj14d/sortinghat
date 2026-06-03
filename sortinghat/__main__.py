"""
CLI entry: python -m sortinghat

Examples:
  python -m sortinghat organize ~/Downloads ~/Sorted --dry-run
  python -m sortinghat analyze ~/Downloads
  python -m sortinghat duplicates ~/Downloads --json
  python -m sortinghat undo --dest ~/Sorted --preview
  python -m sortinghat history --dest ~/Sorted
"""

from __future__ import annotations

import argparse
import logging
import sys

from sortinghat import __version__
from sortinghat.cli.commands import (
    MODE_CHOICES,
    cmd_analyze,
    cmd_doctor,
    cmd_duplicates,
    cmd_history,
    cmd_organize,
    cmd_rules,
    cmd_undo,
)
from sortinghat.operation_log import JsonOperationFormatter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortinghat",
        description=(
            "SortingHat — local offline file organizer "
            "(Windows / Linux / synced mobile files)"
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--json-log",
        action="store_true",
        help="Emit structured JSON logs to stderr",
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
        help="Preview only; do not move files (recommended first)",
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
    org.add_argument(
        "--enrich-media",
        action="store_true",
        help="Read EXIF/ID3 metadata when sortinghat[media] is installed",
    )
    org.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    org.add_argument("--quiet", action="store_true", help="Summary line only")
    org.set_defaults(func=cmd_organize)

    dup = sub.add_parser("duplicates", help="Report duplicate files (read-only)")
    dup.add_argument("path", help="Directory to scan")
    dup.add_argument("--no-recurse", action="store_true")
    dup.add_argument("--workers", type=int, default=4)
    dup.add_argument("--json", action="store_true")
    dup.add_argument("--output", metavar="PATH", help="Write JSON report to file")
    dup.set_defaults(func=cmd_duplicates)

    analyze = sub.add_parser("analyze", help="Storage analytics (read-only)")
    analyze.add_argument("path", help="Directory to analyze")
    analyze.add_argument("--no-recurse", action="store_true")
    analyze.add_argument("--workers", type=int, default=4)
    analyze.add_argument("--rules", metavar="PATH")
    analyze.add_argument("--skip-duplicates", action="store_true")
    analyze.add_argument("--json", action="store_true")
    analyze.set_defaults(func=cmd_analyze)

    undo = sub.add_parser("undo", help="Restore files from transaction history")
    undo.add_argument(
        "--dest",
        metavar="PATH",
        help="Destination root containing .sortinghat/history.json",
    )
    undo.add_argument("--log", metavar="PATH", help="Legacy move_log_*.json path")
    undo.add_argument("--run-id", metavar="ID", help="Undo a specific transaction")
    undo.add_argument("--preview", action="store_true", help="Show planned restore without moving")
    undo.add_argument("--dry-run", action="store_true", help="Alias for --preview execution path")
    undo.add_argument("--json", action="store_true")
    undo.set_defaults(func=cmd_undo)

    hist = sub.add_parser("history", help="List organization transactions")
    hist.add_argument("--dest", required=True, metavar="PATH")
    hist.add_argument("--all", action="store_true", help="Include undone transactions")
    hist.add_argument("--json", action="store_true")
    hist.set_defaults(func=cmd_history)

    sub.add_parser("doctor", help="Check core and optional dependencies").set_defaults(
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
            "GUI dependencies missing. Install with: pip install -e \".[gui]\"",
            file=sys.stderr,
        )
        print(exc, file=sys.stderr)
        return 1
    return gui_main()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    level = logging.DEBUG if args.verbose else logging.INFO
    if getattr(args, "json_log", False):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonOperationFormatter())
        logging.basicConfig(level=level, handlers=[handler])
    else:
        logging.basicConfig(
            level=level,
            format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        )

    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
