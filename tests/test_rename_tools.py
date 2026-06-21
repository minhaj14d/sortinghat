from __future__ import annotations

from pathlib import Path
from datetime import datetime
from sortinghat.rename_tools import clean_filename, make_safe_filename, suggest_iso_rename


def test_clean_filename():
    assert clean_filename("my_document_copy") == "my_document"
    assert clean_filename("holiday_photo (1)") == "holiday_photo"
    assert clean_filename("project_final_updated_new") == "project"
    assert clean_filename("copy_document_updated") == "document"
    assert clean_filename("copy") == "unnamed"
    assert clean_filename("  spaces  and--dashes__ ") == "spaces and-dashes"


def test_make_safe_filename():
    assert make_safe_filename("document/name:with?invalid<chars>") == "document_name_with_invalid_chars"
    assert make_safe_filename("normal_filename.txt") == "normal_filename.txt"


def test_suggest_iso_rename(tmp_path: Path):
    file_path = tmp_path / "my_photo_copy.jpg"
    file_path.write_bytes(b"test data")

    mtime = file_path.stat().st_mtime
    dt = datetime.fromtimestamp(mtime)
    expected_prefix = dt.strftime("%Y-%m-%d_%H-%M-%S")

    suggested = suggest_iso_rename(file_path)
    assert suggested == f"{expected_prefix}_my_photo.jpg"


def test_suggest_iso_rename_nonexistent():
    path = Path("does_not_exist_copy.txt")
    suggested = suggest_iso_rename(path)
    assert suggested.endswith("_does_not_exist.txt")
    assert "UNKNOWN" in suggested
