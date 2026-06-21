from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Tuple
from PySide6 import QtCore
from send2trash import send2trash

logger = logging.getLogger(__name__)


class DeleteWorker(QtCore.QThread):
    # Signals:
    # progress(current_index, total_count, current_file_path)
    # finished(deleted_count, errors_list)
    progress = QtCore.Signal(int, int, str)
    finished = QtCore.Signal(int, list)

    def __init__(self, file_paths: List[Path], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.file_paths = file_paths

    def run(self) -> None:
        deleted_count = 0
        errors: List[Tuple[str, str]] = []
        total = len(self.file_paths)

        for idx, path in enumerate(self.file_paths, start=1):
            try:
                if path.exists():
                    send2trash(path)
                    deleted_count += 1
                self.progress.emit(idx, total, str(path))
            except Exception as exc:
                logger.exception("Failed to delete %s: %s", path, exc)
                errors.append((str(path), str(exc)))
                self.progress.emit(idx, total, f"Error: {exc}")

        self.finished.emit(deleted_count, errors)
