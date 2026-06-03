"""Safe file move with cross-device copy fallback."""

from __future__ import annotations

import errno
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from sortinghat.errors import MoveError

logger = logging.getLogger(__name__)


@dataclass
class MoveRecord:
    original_path: str
    new_path: str


def safe_move(src: Path, dst: Path) -> None:
    """
    Move src to dst. On cross-device errors, copy then delete source.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(src), str(dst))
        return
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EINVAL):
            raise MoveError(f"Move failed: {src} -> {dst}: {exc}") from exc

    try:
        shutil.copy2(str(src), str(dst))
        if dst.exists() and dst.stat().st_size == src.stat().st_size:
            os.unlink(str(src))
        else:
            raise MoveError(f"Copy verification failed: {src} -> {dst}")
    except OSError as exc:
        raise MoveError(f"Cross-device move failed: {src} -> {dst}: {exc}") from exc
