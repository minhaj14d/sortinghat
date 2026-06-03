from __future__ import annotations

import concurrent.futures
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


@dataclass
class FileMetadata:
    """Metadata for a discovered file."""

    path: Path
    size_bytes: int
    modified_time: float
    media_type: Optional[str] = None
    captured_date: Optional[float] = None
    artist: Optional[str] = None
    album: Optional[str] = None
    camera_model: Optional[str] = None

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()

    @property
    def effective_date(self) -> float:
        """EXIF/ID3 date when available, otherwise file modified time."""
        return self.captured_date if self.captured_date is not None else self.modified_time


def _scan_single_directory(directory: Path) -> List[FileMetadata]:
    results: List[FileMetadata] = []
    try:
        with os.scandir(directory) as it:
            for entry in it:
                if not entry.is_file(follow_symlinks=False):
                    continue
                try:
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                results.append(
                    FileMetadata(
                        path=Path(entry.path),
                        size_bytes=stat.st_size,
                        modified_time=stat.st_mtime,
                    )
                )
    except OSError:
        return []
    return results


def scan_directory(
    root: Path,
    include_subdirectories: bool = True,
    max_workers: int = 4,
    *,
    enrich_media: bool = False,
) -> List[FileMetadata]:
    """
    Multi-threaded scan of a directory tree.

    Returns a flat list of FileMetadata objects.
    """
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"Root path is not a directory: {root}")

    directories: List[Path] = [root]
    if include_subdirectories:
        for dirpath, dirnames, _ in os.walk(root):
            for dirname in dirnames:
                directories.append(Path(dirpath) / dirname)

    results: List[FileMetadata] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_dir = {executor.submit(_scan_single_directory, d): d for d in directories}
        for future in concurrent.futures.as_completed(future_to_dir):
            try:
                files = future.result()
            except Exception:
                continue
            results.extend(files)

    if enrich_media and results:
        from sortinghat.metadata import enrich_files

        results = enrich_files(results, enabled=True)

    return results
