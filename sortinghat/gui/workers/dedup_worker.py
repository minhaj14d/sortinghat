from __future__ import annotations

import logging
from typing import List
from PySide6 import QtCore

from sortinghat.dedup import DuplicateDetector, DedupReport, FileEntry

logger = logging.getLogger(__name__)


class DedupWorker(QtCore.QThread):
    progress = QtCore.Signal(str)
    finished = QtCore.Signal(DedupReport)

    def __init__(self, files: List[FileEntry], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.files = files
        self.detector = DuplicateDetector()

    def run(self) -> None:
        try:
            self.progress.emit("Dedup scan started")
            self.progress.emit(f"Processing {len(self.files)} files")

            # Stage 1: Group by size
            self.progress.emit("Grouping files by size...")
            size_groups = self.detector._group_by_size(self.files)
            candidate_groups = self.detector._filter_candidates(size_groups)

            if not candidate_groups:
                self.progress.emit("No candidate duplicate files by size found.")
                self.finished.emit(DedupReport())
                return

            # Stage 2: Quick hash
            self.progress.emit(f"Found {len(candidate_groups)} size candidate files. Computing quick hashes...")
            quick_groups = self.detector._group_by_quick_hash(candidate_groups)

            if not quick_groups:
                self.progress.emit("No candidate duplicate files by quick hash found.")
                self.finished.emit(DedupReport())
                return

            # Stage 3: Full hash
            self.progress.emit("Computing full hashes for matching candidates...")
            final_groups = self.detector._group_by_full_hash(quick_groups)

            # Stage 4: Build report
            self.progress.emit("Generating duplicate report...")
            report = self.detector._build_report(final_groups)

            self.finished.emit(report)
        except Exception as exc:
            logger.exception("Error in DedupWorker: %s", exc)
            self.progress.emit(f"Error during deduplication: {exc}")
            self.finished.emit(DedupReport())
