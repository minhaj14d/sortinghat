from __future__ import annotations

from pathlib import Path
from PySide6 import QtCore

from sortinghat.gui.workers.delete_worker import DeleteWorker


def test_delete_worker_integration(tmp_tree, tmp_path: Path):
    # Setup QCoreApplication if not present
    app = QtCore.QCoreApplication.instance()
    if app is None:
        app = QtCore.QCoreApplication([])

    file1 = tmp_tree("a.dat", b"content")
    file2 = tmp_tree("b.dat", b"content")

    assert file1.exists()
    assert file2.exists()

    worker = DeleteWorker([file1, file2])

    progress_calls = []
    def on_progress(curr, tot, path):
        progress_calls.append((curr, tot, path))

    finished_calls = []
    def on_finished(count, errs):
        finished_calls.append((count, errs))

    worker.progress.connect(on_progress)
    worker.finished.connect(on_finished)

    # Run logic synchronously in test
    worker.run()

    assert len(progress_calls) == 2
    assert len(finished_calls) == 1

    deleted_count, errors = finished_calls[0]
    assert deleted_count == 2
    assert len(errors) == 0

    assert not file1.exists()
    assert not file2.exists()
