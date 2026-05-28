from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Sequence

from sortinghat.classifier import RuleConfig
from sortinghat.paths import config_path


MODE_CHOICES = ("file_type", "date", "app", "size", "semantic")


def _print_results_table(results: Sequence, file) -> None:
    if not results:
        print("No files matched.", file=file)
        return

    rows = [
        (
            r.file.path.name[:40],
            str(r.file.path)[:60],
            ", ".join(r.tags)[:40],
            r.target_subfolder[:50],
        )
        for r in results
    ]
    headers = ("Name", "Source", "Tags", "Target folder")
    widths = [
        max(len(headers[i]), max(len(row[i]) for row in rows))
        for i in range(4)
    ]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(c.ljust(widths[i]) for i, c in enumerate(cells))

    print(line(headers), file=file)
    print(line("-" * w for w in widths), file=file)
    for row in rows:
        print(line(row), file=file)


def cmd_organize(args) -> int:
    from sortinghat.organizer import OrganizeConfig, Organizer

    source = Path(args.source).expanduser().resolve()
    dest = Path(args.dest).expanduser().resolve()

    if not source.is_dir():
        print(f"Error: source is not a directory: {source}", file=sys.stderr)
        return 1

    modes: List[str] = list(args.modes) if args.modes else ["file_type"]
    if not modes:
        print("Error: select at least one mode.", file=sys.stderr)
        return 1

    config = OrganizeConfig(
        source_dir=source,
        destination_root=dest,
        include_subdirectories=not args.no_recurse,
        modes=modes,
        dry_run=args.dry_run,
        skip_semantic_mb=args.skip_semantic_mb,
        max_workers=args.workers,
        rules_path=Path(args.rules).expanduser() if args.rules else None,
    )

    organizer = Organizer(config=config, log_callback=lambda m: print(m))

    try:
        summary = organizer.run()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        payload = {
            "files_processed": summary.files_processed,
            "files_moved": summary.files_moved,
            "move_log": str(summary.move_log_path) if summary.move_log_path else None,
            "dry_run": args.dry_run,
            "items": [
                {
                    "name": r.file.path.name,
                    "source": str(r.file.path),
                    "tags": r.tags,
                    "target_subfolder": r.target_subfolder,
                }
                for r in summary.results
            ],
        }
        print(json.dumps(payload, indent=2))
    elif args.quiet:
        print(
            f"Processed {summary.files_processed} files; "
            f"moved {summary.files_moved}"
            + (" (dry run)" if args.dry_run else "")
        )
    else:
        _print_results_table(summary.results, sys.stdout)
        print()
        print(
            f"Done. Processed {summary.files_processed}, "
            f"moved {summary.files_moved}"
            + (" (dry run — no files changed)" if args.dry_run else "")
        )
        if summary.move_log_path:
            print(f"Move log: {summary.move_log_path}")

    return 0


def cmd_undo(args) -> int:
    from sortinghat.organizer import find_latest_move_log, undo_last_operation

    log_path: Path | None = None
    if args.log:
        log_path = Path(args.log).expanduser()
    elif args.dest:
        log_path = find_latest_move_log(Path(args.dest).expanduser())
    else:
        print("Error: pass --log or --dest to locate a move log.", file=sys.stderr)
        return 1

    if not log_path or not log_path.is_file():
        print(f"Error: move log not found: {log_path}", file=sys.stderr)
        return 1

    restored = undo_last_operation(log_path)
    print(f"Restored {restored} file(s) from {log_path}")
    return 0


def cmd_doctor(args) -> int:
    from sortinghat.deps import format_repair_hint, verify_ai_stack

    problems = verify_ai_stack()
    if not problems:
        print("All checked dependencies are OK.")
        return 0

    print("Problems found:")
    for p in problems:
        print(f"  - {p}")
    print()
    print(format_repair_hint())
    if getattr(args, "fix", False):
        print("Run: .venv\\Scripts\\python.exe scripts\\bootstrap_deps.py")
        print("  or: .\\scripts\\repair_venv.ps1")
    return 1


def cmd_rules(args) -> int:
    path = Path(args.rules).expanduser() if args.rules else config_path("rules.json")
    rules = RuleConfig.from_json(path)
    if args.json:
        print(json.dumps({"path": str(path), "categories": dict(rules.categories)}, indent=2))
        return 0

    print(f"Rules: {path}\n")
    for category, exts in sorted(rules.categories.items()):
        print(f"  {category}: {', '.join(exts)}")
    return 0
