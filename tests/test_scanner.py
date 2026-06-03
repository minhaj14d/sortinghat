from __future__ import annotations

from pathlib import Path

from sortinghat.scanner import scan_directory


def test_scan_directory_finds_files(tmp_tree, tmp_path: Path):
    tmp_tree("a.txt", b"hello")
    tmp_tree("sub/b.txt", b"world")

    files = scan_directory(tmp_path, max_workers=2)
    names = {f.path.name for f in files}
    assert names == {"a.txt", "b.txt"}


def test_scan_no_recurse(tmp_tree, tmp_path: Path):
    tmp_tree("a.txt")
    tmp_tree("sub/b.txt")

    files = scan_directory(tmp_path, include_subdirectories=False)
    assert len(files) == 1
    assert files[0].path.name == "a.txt"


def test_file_metadata_effective_date():
    from sortinghat.scanner import FileMetadata

    f = FileMetadata(
        path=Path("photo.jpg"),
        size_bytes=100,
        modified_time=1000.0,
        captured_date=2000.0,
    )
    assert f.effective_date == 2000.0
