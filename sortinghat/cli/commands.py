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
        enrich_media=getattr(args, "enrich_media", False),
    )

    organizer = Organizer(config=config, log_callback=lambda m: print(m))

    try:
        summary = organizer.run()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        payload = {
            "run_id": summary.run_id,
            "files_processed": summary.files_processed,
            "files_moved": summary.files_moved,
            "move_log": str(summary.move_log_path) if summary.move_log_path else None,
            "history": str(summary.history_path) if summary.history_path else None,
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
            f"moved {summary.files_moved} (run_id={summary.run_id})"
            + (" (dry run)" if args.dry_run else "")
        )
    else:
        _print_results_table(summary.results, sys.stdout)
        print()
        print(
            f"Done. Processed {summary.files_processed}, "
            f"moved {summary.files_moved} (run_id={summary.run_id})"
            + (" (dry run — no files changed)" if args.dry_run else "")
        )
        if summary.move_log_path:
            print(f"Move log: {summary.move_log_path}")
        if summary.history_path:
            print(f"History: {summary.history_path}")

    return 0


def cmd_undo(args) -> int:
    from sortinghat.errors import UndoError
    from sortinghat.history import execute_undo, preview_undo
    from sortinghat.organizer import find_latest_move_log, undo_last_operation

    dest_root = Path(args.dest).expanduser().resolve() if args.dest else None

    if dest_root and (dest_root / ".sortinghat" / "history.json").is_file():
        try:
            if args.preview:
                preview = preview_undo(dest_root, args.run_id)
                print(json.dumps(preview, indent=2) if args.json else _format_undo_preview(preview))
                return 0
            result = execute_undo(dest_root, args.run_id, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, indent=2))
            elif args.dry_run:
                count = result["restore_count"]
                print(f"Would restore {count} file(s) (run_id={result['run_id']})")
            else:
                print(f"Restored {result['restored']} file(s) (run_id={result['run_id']})")
            return 0
        except UndoError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    log_path: Path | None = None
    if args.log:
        log_path = Path(args.log).expanduser()
    elif dest_root:
        log_path = find_latest_move_log(dest_root)
    else:
        print("Error: pass --dest or --log to locate undo data.", file=sys.stderr)
        return 1

    if not log_path or not log_path.is_file():
        print(f"Error: move log not found: {log_path}", file=sys.stderr)
        return 1

    if args.preview or args.dry_run:
        print(
            "Legacy move log undo does not support preview; "
            "use .sortinghat/history.json",
            file=sys.stderr,
        )
        return 1

    restored = undo_last_operation(log_path)
    print(f"Restored {restored} file(s) from {log_path}")
    return 0


def _format_undo_preview(preview: dict) -> str:
    lines = [
        f"Undo preview for run_id={preview['run_id']} ({preview['restore_count']} files)",
    ]
    for step in preview.get("planned", [])[:20]:
        lines.append(f"  {step['from']} -> {step['to']}")
    if preview["restore_count"] > 20:
        lines.append(f"  ... and {preview['restore_count'] - 20} more")
    return "\n".join(lines)


def cmd_history(args) -> int:
    from sortinghat.history import list_transactions

    dest = Path(args.dest).expanduser().resolve()
    txs = list_transactions(dest, include_undone=args.all)
    if args.json:
        print(json.dumps([t.to_dict() for t in txs], indent=2))
        return 0

    if not txs:
        print("No transactions recorded.")
        return 0

    for tx in txs:
        status = "undone" if tx.undone else "active"
        print(
            f"{tx.run_id}  {tx.timestamp}  moved={len(tx.operations)}  "
            f"modes={','.join(tx.modes)}  [{status}]"
        )
    return 0


def cmd_duplicates(args) -> int:
    from sortinghat.dedupe import find_duplicates
    from sortinghat.scanner import scan_directory

    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: not a directory: {root}", file=sys.stderr)
        return 1

    files = scan_directory(
        root,
        include_subdirectories=not args.no_recurse,
        max_workers=args.workers,
    )
    report = find_duplicates(files)

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"Scanned {report.files_scanned} files")
        print(f"Duplicate groups: {len(report.groups)}")
        print(f"Wasted space estimate: {report.wasted_bytes / (1024 * 1024):.2f} MB")
        for group in report.groups[:20]:
            print(f"\n[{group.group_id}] keep: {group.recommended_keep}")
            for p in group.file_paths:
                marker = " *" if p == group.recommended_keep else ""
                print(f"  {p}{marker}")
        if len(report.groups) > 20:
            print(f"\n... {len(report.groups) - 20} more groups (use --json)")

    if args.output:
        out = Path(args.output).expanduser()
        with out.open("w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
        print(f"Report written to {out}")

    return 0


def cmd_analyze(args) -> int:
    from sortinghat.analytics import analyze_directory

    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: not a directory: {root}", file=sys.stderr)
        return 1

    report = analyze_directory(
        root,
        include_subdirectories=not args.no_recurse,
        max_workers=args.workers,
        rules_path=Path(args.rules).expanduser() if args.rules else None,
        skip_duplicates=args.skip_duplicates,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
        return 0

    mb = report.total_size_bytes / (1024 * 1024)
    print(f"Root: {report.root}")
    print(f"Files: {report.total_files:,}  Total: {mb:.1f} MB")
    wasted_mb = report.duplicate_wasted_bytes / (1024 * 1024)
    print(
        f"Duplicate groups: {report.duplicate_groups}  "
        f"Wasted: {wasted_mb:.1f} MB"
    )
    print("\nTop extensions:")
    for ext, count in list(report.by_extension.items())[:10]:
        print(f"  {ext}: {count}")
    print("\nBy category:")
    for cat, count in list(report.by_category.items())[:10]:
        print(f"  {cat}: {count}")
    print("\nLargest files:")
    for item in report.largest_files[:10]:
        print(f"  {item.size_bytes / (1024 * 1024):.1f} MB  {item.path}")
    print("\nSuggestions:")
    for s in report.cleanup_suggestions:
        print(f"  - {s}")
    return 0


def cmd_doctor(args) -> int:
    from sortinghat.deps import format_repair_hint, verify_ai_stack, verify_media_stack

    problems = verify_ai_stack()
    media_problems = verify_media_stack()
    if not problems and not media_problems:
        print("Core dependencies OK.")
        print("Optional [ai]: OK")
        print("Optional [media]: OK")
        return 0

    print("Problems found:")
    if problems:
        print("  [ai]:")
        for p in problems:
            print(f"    - {p}")
    else:
        print("  [ai]: OK")
    if media_problems:
        print("  [media]:")
        for p in media_problems:
            print(f"    - {p}")
    else:
        print("  [media]: OK")
    print()
    print(format_repair_hint())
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
