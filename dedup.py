from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Iterable, Optional, Tuple
from collections import defaultdict


# ----------------------------
# Data structures
# ----------------------------

@dataclass
class FileEntry:
    path: Path
    size: int


@dataclass
class DuplicateGroup:
    hash: str
    files: List[FileEntry] = field(default_factory=list)

    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    def keep_candidate(self) -> FileEntry:
        """
        Default rule:
        - keep the first file (can be replaced with smarter logic later)
        """
        return self.files[0]


@dataclass
class DedupReport:
    groups: List[DuplicateGroup] = field(default_factory=list)

    def total_duplicates(self) -> int:
        return sum(len(g.files) - 1 for g in self.groups if len(g.files) > 1)

    def wasted_space(self) -> int:
        return sum(
            g.total_size() - g.keep_candidate().size
            for g in self.groups
            if len(g.files) > 1
        )


# ----------------------------
# Core deduplicator
# ----------------------------

class DuplicateDetector:
    """
    3-stage dedup system:
    1. Group by file size
    2. Quick hash (first 1MB)
    3. Full hash (only for candidates)
    """

    def __init__(
        self,
        quick_chunk_size: int = 1024 * 1024,   # 1MB
        full_chunk_size: int = 4 * 1024 * 1024  # 4MB
    ):
        self.quick_chunk_size = quick_chunk_size
        self.full_chunk_size = full_chunk_size

    # ----------------------------
    # Public API
    # ----------------------------

    def find_duplicates(
        self,
        files: Iterable[FileEntry],
        use_full_hash: bool = True
    ) -> DedupReport:

        size_groups = self._group_by_size(files)
        candidate_groups = self._filter_candidates(size_groups)

        quick_groups = self._group_by_quick_hash(candidate_groups)

        if not use_full_hash:
            return self._build_report(quick_groups)

        final_groups = self._group_by_full_hash(quick_groups)

        return self._build_report(final_groups)

    # ----------------------------
    # Stage 1: size grouping
    # ----------------------------

    def _group_by_size(
        self,
        files: Iterable[FileEntry]
    ) -> Dict[int, List[FileEntry]]:

        groups = defaultdict(list)

        for f in files:
            try:
                groups[f.size].append(f)
            except Exception:
                continue

        return groups

    def _filter_candidates(
        self,
        size_groups: Dict[int, List[FileEntry]]
    ) -> List[FileEntry]:

        return [
            f
            for group in size_groups.values()
            if len(group) > 1
            for f in group
        ]

    # ----------------------------
    # Stage 2: quick hash
    # ----------------------------

    def _quick_hash(self, path: Path) -> str:
        h = hashlib.blake2b()

        try:
            with open(path, "rb") as f:
                chunk = f.read(self.quick_chunk_size)
                h.update(chunk)
        except Exception:
            return ""

        return h.hexdigest()

    def _group_by_quick_hash(
        self,
        files: List[FileEntry]
    ) -> Dict[str, List[FileEntry]]:

        groups = defaultdict(list)

        for f in files:
            qh = self._quick_hash(f.path)
            if qh:
                groups[qh].append(f)

        return {
            h: fs for h, fs in groups.items()
            if len(fs) > 1
        }

    # ----------------------------
    # Stage 3: full hash
    # ----------------------------

    def _full_hash(self, path: Path) -> str:
        h = hashlib.blake2b()

        try:
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(self.full_chunk_size)
                    if not chunk:
                        break
                    h.update(chunk)
        except Exception:
            return ""

        return h.hexdigest()

    def _group_by_full_hash(
        self,
        quick_groups: Dict[str, List[FileEntry]]
    ) -> Dict[str, List[FileEntry]]:

        final_groups = defaultdict(list)

        for group in quick_groups.values():
            for f in group:
                fh = self._full_hash(f.path)
                if fh:
                    final_groups[fh].append(f)

        return {
            h: fs for h, fs in final_groups.items()
            if len(fs) > 1
        }

    # ----------------------------
    # Report builder
    # ----------------------------

    def _build_report(
        self,
        groups: Dict[str, List[FileEntry]]
    ) -> DedupReport:

        report = DedupReport()

        for h, files in groups.items():
            report.groups.append(
                DuplicateGroup(hash=h, files=files)
            )

        return report


# ----------------------------
# Helper for SortingHat integration
# ----------------------------

def build_file_entries(paths: List[Path]) -> List[FileEntry]:
    """
    Converts raw paths into FileEntry objects safely.
    """
    entries = []

    for p in paths:
        try:
            if p.exists() and p.is_file():
                entries.append(FileEntry(path=p, size=p.stat().st_size))
        except Exception:
            continue

    return entries
