from __future__ import annotations

from pathlib import Path
from PySide6 import QtCore

from sortinghat.gui.workers.rename_worker import RenameWorker


def test_rename_worker_integration(tmp_tree, tmp_path: Path):
    # Setup QCoreApplication if not present
    app = QtCore.QCoreApplication.instance()
    if app is None:
        app = QtCore.QCoreApplication([])

    file1 = tmp_tree("old1.dat", b"content")
    file2 = tmp_tree("old2.dat", b"content")

    dest1 = tmp_path / "new1.dat"
    dest2 = tmp_path / "new2.dat"

    assert file1.exists()
    assert file2.exists()
    assert not dest1.exists()
    assert not dest2.exists()

    worker = RenameWorker([(file1, dest1), (file2, dest2)])

    progress_calls = []
    def on_progress(curr, tot, old_name):
        progress_calls.append((curr, tot, old_name))

    finished_calls = []
    def on_finished(count, errs):
        finished_calls.append((count, errs))

    worker.progress.connect(on_progress)
    worker.finished.connect(on_finished)

    # Run logic synchronously in test
    worker.run()

    assert len(progress_calls) == 2
    assert len(finished_calls) == 1

    renamed_count, errors = finished_calls[0]
    assert renamed_count == 2
    assert len(errors) == 0

    assert not file1.exists()
    assert not file2.exists()
    assert dest1.exists()
    assert dest2.exists()
