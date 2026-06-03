from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sortinghat.classifier import RuleBasedClassifier, RuleConfig
from sortinghat.scanner import FileMetadata


def _file(path: Path, mtime: float = 1700000000.0) -> FileMetadata:
    return FileMetadata(path=path, size_bytes=1024, modified_time=mtime)


def test_classify_file_type(tmp_path: Path):
    rules_path = Path(__file__).resolve().parents[1] / "sortinghat" / "data" / "rules.json"
    rules = RuleConfig.from_json(rules_path)
    clf = RuleBasedClassifier(rules)

    result = clf.classify_file(_file(tmp_path / "doc.pdf"), modes=["file_type"])
    assert result.target_subfolder == "Documents"


def test_classify_date_uses_captured_date(tmp_path: Path):
    rules_path = Path(__file__).resolve().parents[1] / "sortinghat" / "data" / "rules.json"
    clf = RuleBasedClassifier(RuleConfig.from_json(rules_path))

    captured = datetime(2024, 3, 15).timestamp()
    f = FileMetadata(
        path=tmp_path / "photo.jpg",
        size_bytes=100,
        modified_time=datetime(2010, 1, 1).timestamp(),
        captured_date=captured,
    )
    result = clf.classify_file(f, modes=["date"])
    assert Path(result.target_subfolder) == Path("2024/03")


def test_classify_combined_modes(tmp_path: Path):
    rules_path = Path(__file__).resolve().parents[1] / "sortinghat" / "data" / "rules.json"
    clf = RuleBasedClassifier(RuleConfig.from_json(rules_path))
    f = _file(tmp_path / "app.apk")
    result = clf.classify_file(f, modes=["file_type", "app"])
    assert "Android" in result.target_subfolder
