from __future__ import annotations

import json
import logging
import shutil
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from sortinghat.classifier import ClassificationResult, RuleBasedClassifier, RuleConfig
from sortinghat.paths import config_path
from sortinghat.scanner import FileMetadata, scan_directory

logger = logging.getLogger(__name__)

VALID_MODES = frozenset({"file_type", "date", "app", "size", "semantic"})


@dataclass
class OrganizeConfig:
    source_dir: Path
    destination_root: Path
    include_subdirectories: bool
    modes: Sequence[str]
    dry_run: bool
    skip_semantic_mb: int = 25
    max_workers: int = 4
    rules_path: Optional[Path] = None

    def __post_init__(self) -> None:
        unknown = set(self.modes) - VALID_MODES
        if unknown:
            raise ValueError(f"Unknown mode(s): {', '.join(sorted(unknown))}")


@dataclass
class MoveRecord:
    original_path: str
    new_path: str


@dataclass
class OrganizeSummary:
    files_processed: int
    files_moved: int
    move_log_path: Optional[Path]
    results: List[ClassificationResult]


ProgressCallback = Callable[[int, int, ClassificationResult], None]
LogCallback = Callable[[str], None]


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()


def _default_log_callback(message: str) -> None:
    logger.info(message)


def _load_defaults() -> dict:
    path = config_path("defaults.json")
    if not path.is_file():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


class Organizer:
    """
    Coordinates scanning, semantic classification, rule-based paths, and moves.
    Usable from CLI, GUI, or future mobile/desktop wrappers.
    """

    def __init__(
        self,
        config: OrganizeConfig,
        cancellation_token: Optional[CancellationToken] = None,
        progress_callback: Optional[ProgressCallback] = None,
        log_callback: Optional[LogCallback] = None,
    ) -> None:
        self.config = config
        self.cancellation_token = cancellation_token or CancellationToken()
        self.progress_callback = progress_callback
        self.log_callback = log_callback or _default_log_callback

        rules_path = config.rules_path or config_path("rules.json")
        self._rules = RuleConfig.from_json(rules_path)
        self._rule_classifier = RuleBasedClassifier(self._rules)
        self._semantic_classifier = None

    def _log(self, message: str) -> None:
        self.log_callback(message)

    def run(self) -> OrganizeSummary:
        defaults = _load_defaults()
        source = self.config.source_dir
        dest_root = self.config.destination_root

        if not source.is_dir():
            raise ValueError(f"Source directory does not exist: {source}")
        dest_root.mkdir(parents=True, exist_ok=True)

        max_workers = self.config.max_workers or int(defaults.get("max_workers", 4))
        skip_mb = self.config.skip_semantic_mb or int(defaults.get("skip_semantic_mb", 25))

        self._log(f"Scanning directory: {source}")
        files = scan_directory(
            source,
            include_subdirectories=self.config.include_subdirectories,
            max_workers=max_workers,
        )
        total_files = len(files)
        self._log(f"Discovered {total_files} files")

        all_results: List[ClassificationResult] = []

        if total_files == 0:
            return OrganizeSummary(
                files_processed=0,
                files_moved=0,
                move_log_path=None,
                results=[],
            )

        semantic_indices: List[int] = []
        semantic_texts: List[str] = []

        if "semantic" in self.config.modes:
            from sortinghat.text_extraction import extract_text_for_semantic

            max_bytes = skip_mb * 1024 * 1024
            for idx, file in enumerate(files):
                if file.size_bytes > max_bytes:
                    continue
                text = extract_text_for_semantic(file.path)
                if not text:
                    continue
                semantic_indices.append(idx)
                semantic_texts.append(text)

        semantic_labels: Dict[int, str] = {}
        if semantic_texts:
            self._log(f"Running semantic analysis on {len(semantic_texts)} files")
            if self._semantic_classifier is None:
                from sortinghat.deps import ensure_ai_stack
                from sortinghat.semantic import SemanticClassifier

                ensure_ai_stack()
                self._semantic_classifier = SemanticClassifier()
            predictions = self._semantic_classifier.classify_batch(semantic_texts)
            for i, pred in enumerate(predictions):
                if pred.label:
                    semantic_labels[semantic_indices[i]] = pred.label

        move_records: List[MoveRecord] = []
        files_moved = 0

        for idx, file in enumerate(files, start=1):
            if self.cancellation_token.is_cancelled():
                self._log("Operation cancelled.")
                break

            semantic_label = semantic_labels.get(idx - 1)
            result = self._rule_classifier.classify_file(
                file, modes=self.config.modes, semantic_label=semantic_label
            )
            all_results.append(result)

            if self.progress_callback:
                self.progress_callback(idx, total_files, result)

            if self.config.dry_run:
                continue

            relative_subfolder = Path(result.target_subfolder)
            target_dir = dest_root / relative_subfolder
            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / file.path.name
            final_target = self._resolve_conflict(target_path)

            try:
                shutil.move(str(file.path), str(final_target))
                move_records.append(
                    MoveRecord(
                        original_path=str(file.path),
                        new_path=str(final_target),
                    )
                )
                files_moved += 1
            except Exception as exc:  # noqa: BLE001
                self._log(f"Failed to move {file.path} -> {final_target}: {exc}")

        move_log_path: Optional[Path] = None
        if move_records and not self.config.dry_run:
            move_log_path = self._write_move_log(move_records, dest_root)
            self._log(f"Move log saved to {move_log_path}")

        return OrganizeSummary(
            files_processed=total_files,
            files_moved=files_moved,
            move_log_path=move_log_path,
            results=all_results,
        )

    @staticmethod
    def _resolve_conflict(target: Path) -> Path:
        if not target.exists():
            return target
        stem = target.stem
        suffix = target.suffix
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return target.with_name(f"{stem}_{timestamp}{suffix}")

    @staticmethod
    def _write_move_log(records: List[MoveRecord], dest_root: Path) -> Path:
        logs_dir = dest_root / "sortinghat_logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = logs_dir / f"move_log_{timestamp}.json"
        payload = {
            "created_at": datetime.now().isoformat(),
            "records": [asdict(r) for r in records],
        }
        with log_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return log_path


def undo_last_operation(log_file: Path) -> int:
    """Restore files from a move log JSON. Returns count restored."""
    if not log_file.is_file():
        raise ValueError(f"Move log file does not exist: {log_file}")

    with log_file.open("r", encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("records", [])
    restored = 0
    for record in reversed(records):
        original = Path(record["original_path"])
        new = Path(record["new_path"])
        if not new.exists():
            continue
        original.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(new), str(original))
            restored += 1
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to restore %s -> %s: %s", new, original, exc)

    return restored


def find_latest_move_log(dest_root: Path) -> Optional[Path]:
    logs_dir = dest_root / "sortinghat_logs"
    if not logs_dir.is_dir():
        return None
    logs = sorted(logs_dir.glob("move_log_*.json"), reverse=True)
    return logs[0] if logs else None
