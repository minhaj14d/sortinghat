from __future__ import annotations

import concurrent.futures
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List


@dataclass
class FileMetadata:
    """Metadata for a discovered file."""

    path: Path
    size_bytes: int
    modified_time: float

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()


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
        # Directory may not be accessible
        return []
    return results


def scan_directory(
    root: Path,
    include_subdirectories: bool = True,
    max_workers: int = 4,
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
    # Use ThreadPoolExecutor to parallelize scanning of individual directories
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_dir = {executor.submit(_scan_single_directory, d): d for d in directories}
        for future in concurrent.futures.as_completed(future_to_dir):
            try:
                files = future.result()
            except Exception:
                continue
            results.extend(files)

    return results

