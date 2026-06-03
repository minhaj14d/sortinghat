"""Duplicate detection: size prefilter → partial hash → full BLAKE3."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Sequence

from sortinghat.scanner import FileMetadata

logger = logging.getLogger(__name__)

PARTIAL_HASH_BYTES = 64 * 1024
CHUNK_SIZE = 1024 * 1024


@dataclass
class DuplicateGroup:
    group_id: str
    file_paths: List[str]
    total_size: int
    recommended_keep: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DuplicateReport:
    groups: List[DuplicateGroup]
    files_scanned: int
    duplicate_files: int
    wasted_bytes: int

    def to_dict(self) -> dict:
        return {
            "files_scanned": self.files_scanned,
            "duplicate_files": self.duplicate_files,
            "wasted_bytes": self.wasted_bytes,
            "groups": [g.to_dict() for g in self.groups],
        }


def _stream_blake3(path: Path, *, limit: int | None = None) -> str:
    import blake3

    hasher = blake3.blake3()
    read = 0
    with path.open("rb") as f:
        while True:
            to_read = CHUNK_SIZE
            if limit is not None:
                remaining = limit - read
                if remaining <= 0:
                    break
                to_read = min(to_read, remaining)
            chunk = f.read(to_read)
            if not chunk:
                break
            hasher.update(chunk)
            read += len(chunk)
    return hasher.hexdigest()


def partial_hash(path: Path) -> str:
    return _stream_blake3(path, limit=PARTIAL_HASH_BYTES)


def full_hash(path: Path) -> str:
    return _stream_blake3(path)


def _effective_date(file: FileMetadata) -> float:
    return file.captured_date if file.captured_date is not None else file.modified_time


def recommend_keep(files: Sequence[FileMetadata]) -> FileMetadata:
    """Prefer newest file; tie-break by shortest path."""
    return max(files, key=lambda f: (_effective_date(f), -len(str(f.path))))


def find_duplicates(files: Sequence[FileMetadata]) -> DuplicateReport:
    """
    Detect duplicate files using size → partial hash → full hash pipeline.
    Report-only; never modifies files.
    """
    by_size: dict[int, list[FileMetadata]] = defaultdict(list)
    for f in files:
        if f.size_bytes > 0:
            by_size[f.size_bytes].append(f)

    candidate_groups: list[list[FileMetadata]] = [
        group for group in by_size.values() if len(group) > 1
    ]

    duplicate_groups: list[DuplicateGroup] = []
    group_counter = 0

    for size_group in candidate_groups:
        partial_map: dict[str, list[FileMetadata]] = defaultdict(list)
        for f in size_group:
            try:
                ph = partial_hash(f.path)
            except OSError as exc:
                logger.warning("Partial hash failed for %s: %s", f.path, exc)
                continue
            partial_map[ph].append(f)

        for partial_matches in partial_map.values():
            if len(partial_matches) < 2:
                continue

            full_map: dict[str, list[FileMetadata]] = defaultdict(list)
            for f in partial_matches:
                try:
                    fh = full_hash(f.path)
                except OSError as exc:
                    logger.warning("Full hash failed for %s: %s", f.path, exc)
                    continue
                full_map[fh].append(f)

            for dup_set in full_map.values():
                if len(dup_set) < 2:
                    continue
                group_counter += 1
                keep = recommend_keep(dup_set)
                duplicate_groups.append(
                    DuplicateGroup(
                        group_id=f"dup-{group_counter:05d}",
                        file_paths=[str(f.path) for f in dup_set],
                        total_size=dup_set[0].size_bytes * len(dup_set),
                        recommended_keep=str(keep.path),
                    )
                )

    duplicate_file_count = sum(len(g.file_paths) for g in duplicate_groups)
    wasted = sum(g.total_size - (g.total_size // len(g.file_paths)) for g in duplicate_groups)

    return DuplicateReport(
        groups=duplicate_groups,
        files_scanned=len(files),
        duplicate_files=duplicate_file_count,
        wasted_bytes=wasted,
    )
