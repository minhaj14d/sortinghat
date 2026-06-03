from __future__ import annotations

import errno
from pathlib import Path
from unittest.mock import patch

from sortinghat.moves import safe_move


def test_safe_move_same_volume(tmp_tree, tmp_path: Path):
    src = tmp_tree("a.txt", b"data")
    dst = tmp_path / "moved.txt"
    safe_move(src, dst)
    assert dst.read_bytes() == b"data"
    assert not src.exists()


def test_safe_move_cross_device_fallback(tmp_tree, tmp_path: Path):
    src = tmp_tree("a.txt", b"payload")
    dst = tmp_path / "b.txt"

    def fake_move(s, d):
        raise OSError(errno.EXDEV, "cross-device")

    with patch("sortinghat.moves.shutil.move", side_effect=fake_move):
        with patch("sortinghat.moves.shutil.copy2") as copy2:
            def do_copy(s, d):
                Path(d).write_bytes(Path(s).read_bytes())

            copy2.side_effect = do_copy
            safe_move(src, dst)

    assert dst.read_bytes() == b"payload"
    assert not src.exists()
