"""
SortingHat — local, offline file organizer with rule-based and semantic classification.
"""

from __future__ import annotations

__version__ = "0.2.0"

__all__ = [
    "__version__",
    "FileMetadata",
    "OrganizeConfig",
    "Organizer",
    "scan_directory",
    "undo_last_operation",
]


def __getattr__(name: str):
    if name == "FileMetadata":
        from sortinghat.scanner import FileMetadata

        return FileMetadata
    if name in ("OrganizeConfig", "Organizer", "undo_last_operation"):
        from sortinghat import organizer as org

        return getattr(org, name)
    if name == "scan_directory":
        from sortinghat.scanner import scan_directory

        return scan_directory
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
