"""Read-only storage analytics for directory trees."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Sequence

from sortinghat.classifier import RuleConfig
from sortinghat.dedupe import find_duplicates
from sortinghat.paths import config_path
from sortinghat.scanner import FileMetadata, scan_directory


@dataclass
class LargestFile:
    path: str
    size_bytes: int


@dataclass
class AnalyticsReport:
    root: str
    total_files: int
    total_size_bytes: int
    by_extension: dict[str, int]
    by_category: dict[str, int]
    largest_files: List[LargestFile]
    duplicate_wasted_bytes: int
    duplicate_groups: int
    cleanup_suggestions: List[str]

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "total_files": self.total_files,
            "total_size_bytes": self.total_size_bytes,
            "by_extension": self.by_extension,
            "by_category": self.by_category,
            "largest_files": [asdict(f) for f in self.largest_files],
            "duplicate_wasted_bytes": self.duplicate_wasted_bytes,
            "duplicate_groups": self.duplicate_groups,
            "cleanup_suggestions": self.cleanup_suggestions,
        }


def _category_for_file(file: FileMetadata, rules: RuleConfig) -> str:
    return rules.category_for_extension(file.extension) or "Other"


def _build_suggestions(
    files: Sequence[FileMetadata],
    *,
    duplicate_wasted: int,
    by_extension: dict[str, int],
) -> List[str]:
    suggestions: List[str] = []

    if duplicate_wasted > 10 * 1024 * 1024:
        mb = duplicate_wasted / (1024 * 1024)
        suggestions.append(
            f"Run `sortinghat duplicates <path>` — about {mb:.1f} MB "
            "may be reclaimable from duplicates."
        )

    tmp_count = by_extension.get(".tmp", 0) + by_extension.get(".temp", 0)
    if tmp_count > 10:
        suggestions.append(
            f"Remove {tmp_count} temporary (.tmp/.temp) files "
            "after verifying they are unused."
        )

    download_exts = {".crdownload", ".part", ".download"}
    partial = sum(by_extension.get(ext, 0) for ext in download_exts)
    if partial > 0:
        suggestions.append(f"Delete {partial} incomplete download file(s) (.crdownload/.part).")

    large = [f for f in files if f.size_bytes > 500 * 1024 * 1024]
    if len(large) > 5:
        suggestions.append(
            f"Review {len(large)} files over 500 MB — they dominate storage usage."
        )

    installer_count = sum(
        1 for f in files if f.extension in {".exe", ".msi", ".dmg", ".deb", ".apk"}
    )
    if installer_count > 20:
        suggestions.append(
            f"Archive or remove old installers ({installer_count} package files found)."
        )

    if not suggestions:
        suggestions.append("No high-priority cleanup patterns detected.")

    return suggestions


def analyze_directory(
    root: Path,
    *,
    include_subdirectories: bool = True,
    max_workers: int = 4,
    rules_path: Path | None = None,
    skip_duplicates: bool = False,
) -> AnalyticsReport:
    root = root.resolve()
    files = scan_directory(
        root,
        include_subdirectories=include_subdirectories,
        max_workers=max_workers,
    )

    rules = RuleConfig.from_json(rules_path or config_path("rules.json"))
    by_ext_count: Counter[str] = Counter()
    by_cat_count: Counter[str] = Counter()
    total_size = 0

    for f in files:
        by_ext_count[f.extension or "(no ext)"] += 1
        by_cat_count[_category_for_file(f, rules)] += 1
        total_size += f.size_bytes

    largest = sorted(files, key=lambda f: f.size_bytes, reverse=True)[:20]
    largest_files = [LargestFile(path=str(f.path), size_bytes=f.size_bytes) for f in largest]

    dup_wasted = 0
    dup_groups = 0
    if not skip_duplicates and len(files) <= 50000:
        dup_report = find_duplicates(files)
        dup_wasted = dup_report.wasted_bytes
        dup_groups = len(dup_report.groups)
    elif len(files) > 50000:
        dup_wasted = -1  # signal skipped in suggestions

    suggestions = _build_suggestions(
        files,
        duplicate_wasted=max(dup_wasted, 0),
        by_extension=dict(by_ext_count),
    )
    if dup_wasted == -1:
        suggestions.insert(
            0,
            "Duplicate scan skipped (>50k files). Run `sortinghat duplicates` "
            "separately for accurate waste estimate.",
        )

    return AnalyticsReport(
        root=str(root),
        total_files=len(files),
        total_size_bytes=total_size,
        by_extension=dict(by_ext_count.most_common()),
        by_category=dict(by_cat_count.most_common()),
        largest_files=largest_files,
        duplicate_wasted_bytes=max(dup_wasted, 0),
        duplicate_groups=dup_groups,
        cleanup_suggestions=suggestions,
    )
