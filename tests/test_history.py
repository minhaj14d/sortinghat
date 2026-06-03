from __future__ import annotations

from pathlib import Path

from sortinghat.history import (
    append_transaction,
    create_transaction,
    execute_undo,
    list_transactions,
    load_history,
    preview_undo,
)
from sortinghat.moves import MoveRecord


def test_transaction_history_and_undo(tmp_tree, tmp_path: Path):
    dest = tmp_path / "dest"
    dest.mkdir()
    src_a = tmp_tree("src/a.txt", b"aaa")
    moved = dest / "Docs" / "a.txt"
    moved.parent.mkdir(parents=True)
    moved.write_bytes(b"aaa")
    src_a.unlink()

    tx = create_transaction(
        source_dir=tmp_path / "src",
        destination_root=dest,
        modes=["file_type"],
        dry_run=False,
        operations=[MoveRecord(original_path=str(src_a), new_path=str(moved))],
        run_id="testrun001",
    )
    append_transaction(dest, tx)

    store = load_history(dest)
    assert len(store.transactions) == 1
    assert store.transactions[0].run_id == "testrun001"

    preview = preview_undo(dest, "testrun001")
    assert preview["restore_count"] == 1

    result = execute_undo(dest, "testrun001")
    assert result["restored"] == 1
    assert src_a.exists()
    assert not moved.exists()

    active = list_transactions(dest)
    assert len(active) == 0
    all_tx = list_transactions(dest, include_undone=True)
    assert all_tx[0].undone is True


def test_undo_by_latest(tmp_tree, tmp_path: Path):
    dest = tmp_path / "dest"
    dest.mkdir()
    moved = dest / "f.txt"
    moved.write_bytes(b"x")
    original = tmp_tree("orig.txt", b"")

    tx = create_transaction(
        source_dir=tmp_path,
        destination_root=dest,
        modes=["file_type"],
        dry_run=False,
        operations=[MoveRecord(original_path=str(original), new_path=str(moved))],
    )
    append_transaction(dest, tx)

    preview = preview_undo(dest, None)
    assert preview["restore_count"] == 1
