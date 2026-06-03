from __future__ import annotations

from pathlib import Path

from sortinghat.analytics import analyze_directory
from sortinghat.organizer import OrganizeConfig, Organizer


def test_analyze_directory(tmp_tree, tmp_path: Path):
    tmp_tree("a.pdf", b"x" * 100)
    tmp_tree("b.jpg", b"y" * 200)
    tmp_tree("c.pdf", b"z" * 50)

    report = analyze_directory(tmp_path, max_workers=1, skip_duplicates=True)
    assert report.total_files == 3
    assert report.total_size_bytes == 350
    assert report.by_extension[".pdf"] == 2
    assert len(report.cleanup_suggestions) >= 1


def test_organize_dry_run(tmp_tree, tmp_path: Path):
    src = tmp_path / "in"
    dst = tmp_path / "out"
    src.mkdir()
    dst.mkdir()
    (src / "readme.md").write_text("# hello", encoding="utf-8")

    config = OrganizeConfig(
        source_dir=src,
        destination_root=dst,
        include_subdirectories=True,
        modes=["file_type"],
        dry_run=True,
    )
    summary = Organizer(config).run()
    assert summary.files_processed == 1
    assert summary.files_moved == 0
    assert list(src.iterdir())  # file still in place


def test_organize_moves_and_records_history(tmp_tree, tmp_path: Path):
    src = tmp_path / "in"
    dst = tmp_path / "out"
    src.mkdir()
    dst.mkdir()
    f = src / "note.txt"
    f.write_text("data", encoding="utf-8")

    config = OrganizeConfig(
        source_dir=src,
        destination_root=dst,
        include_subdirectories=True,
        modes=["file_type"],
        dry_run=False,
    )
    summary = Organizer(config).run()
    assert summary.files_moved == 1
    assert summary.history_path is not None
    assert (dst / ".sortinghat" / "history.json").is_file()
    assert not f.exists()
