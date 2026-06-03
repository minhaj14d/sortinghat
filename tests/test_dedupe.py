from __future__ import annotations

from pathlib import Path

from sortinghat.dedupe import find_duplicates, full_hash, partial_hash
from sortinghat.scanner import scan_directory


def test_partial_and_full_hash(tmp_tree, tmp_path: Path):
    content = b"duplicate content " * 1000
    p = tmp_tree("a.bin", content)
    assert partial_hash(p)
    assert full_hash(p) == full_hash(p)


def test_find_duplicates_groups_files(tmp_tree, tmp_path: Path):
    content = b"same bytes"
    tmp_tree("a.txt", content)
    tmp_tree("b.txt", content)
    tmp_tree("c.txt", b"different")

    files = scan_directory(tmp_path, max_workers=1)
    report = find_duplicates(files)

    assert report.files_scanned == 3
    assert len(report.groups) == 1
    group = report.groups[0]
    assert len(group.file_paths) == 2
    assert group.recommended_keep in group.file_paths
    assert group.total_size == len(content) * 2


def test_size_prefilter_skips_unique_sizes(tmp_tree, tmp_path: Path):
    tmp_tree("a.txt", b"a")
    tmp_tree("b.txt", b"bb")
    files = scan_directory(tmp_path)
    report = find_duplicates(files)
    assert len(report.groups) == 0


def test_duplicate_report_json(tmp_tree, tmp_path: Path):
    content = b"x" * 100
    tmp_tree("1.dat", content)
    tmp_tree("2.dat", content)
    files = scan_directory(tmp_path)
    report = find_duplicates(files)
    data = report.to_dict()
    assert "groups" in data
    assert data["groups"][0]["group_id"].startswith("dup-")
