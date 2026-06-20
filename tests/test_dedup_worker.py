from __future__ import annotations

from pathlib import Path
from PySide6 import QtCore

from sortinghat.dedup import build_file_entries
from sortinghat.gui.workers.dedup_worker import DedupWorker
from sortinghat.scanner import scan_directory


def test_dedup_worker_integration(tmp_tree, tmp_path: Path):
    # Initialize a QCoreApplication if one doesn't exist
    app = QtCore.QCoreApplication.instance()
    if app is None:
        app = QtCore.QCoreApplication([])

    content = b"duplicate content"
    tmp_tree("file1.bin", content)
    tmp_tree("file2.bin", content)
    tmp_tree("file3.bin", b"different content")

    files = scan_directory(tmp_path)
    entries = build_file_entries([f.path for f in files])
    assert len(entries) == 3

    worker = DedupWorker(entries)

    progress_msgs = []
    def on_progress(msg):
        progress_msgs.append(msg)

    finished_reports = []
    def on_finished(report):
        finished_reports.append(report)

    worker.progress.connect(on_progress)
    worker.finished.connect(on_finished)

    # Run the worker's logic synchronously in the test
    worker.run()

    assert len(progress_msgs) > 0
    assert len(finished_reports) == 1
    report = finished_reports[0]

    assert len(report.groups) == 1
    assert report.total_duplicates() == 1
    assert report.wasted_space() == len(content)
