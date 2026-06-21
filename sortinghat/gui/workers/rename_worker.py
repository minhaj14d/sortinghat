from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Tuple
from PySide6 import QtCore

logger = logging.getLogger(__name__)


class RenameWorker(QtCore.QThread):
    # Signals:
    # progress(current_index, total_count, old_file_name)
    # finished(renamed_count, errors_list)
    progress = QtCore.Signal(int, int, str)
    finished = QtCore.Signal(int, list)

    def __init__(self, rename_tasks: List[Tuple[Path, Path]], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.rename_tasks = rename_tasks

    def run(self) -> None:
        renamed_count = 0
        errors: List[Tuple[str, str]] = []
        total = len(self.rename_tasks)

        for idx, (old_path, new_path) in enumerate(self.rename_tasks, start=1):
            try:
                if old_path.exists():
                    # Create parent directories if they don't exist
                    new_path.parent.mkdir(parents=True, exist_ok=True)
                    old_path.rename(new_path)
                    renamed_count += 1
                self.progress.emit(idx, total, old_path.name)
            except Exception as exc:
                logger.exception("Failed to rename %s -> %s: %s", old_path, new_path, exc)
                errors.append((str(old_path), str(exc)))
                self.progress.emit(idx, total, f"Error: {exc}")

        self.finished.emit(renamed_count, errors)
