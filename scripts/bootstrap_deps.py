"""
Install missing packaging / typing-extensions into .venv without a working pip.

Run:  .venv\\Scripts\\python.exe scripts\\bootstrap_deps.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

WHEELS = {
    "packaging": (
        "https://files.pythonhosted.org/packages/20/12/"
        "86e7f8f05e955dde122f8b8f1d052f5a2ea6666b801eaeb109869e6a2dbfb/"
        "packaging-25.0-py3-none-any.whl"
    ),
    "typing_extensions": (
        "https://files.pythonhosted.org/packages/18/67/"
        "2db0279a9652c19f82772f4fce252e0ddd114d0bf49a178ee244da484ed95/"
        "typing_extensions-4.15.0-py3-none-any.whl"
    ),
}


def site_packages() -> Path:
    for p in sys.path:
        if p.endswith("site-packages"):
            return Path(p)
    raise SystemExit("Could not find site-packages on sys.path")


def install_wheel(url: str, dest: Path) -> None:
    print(f"Downloading {url.split('/')[-1]} ...")
    with tempfile.NamedTemporaryFile(suffix=".whl", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        urllib.request.urlretrieve(url, tmp_path)
        with zipfile.ZipFile(tmp_path) as zf:
            for name in zf.namelist():
                if name.endswith("/"):
                    continue
                target = dest / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
        print(f"  -> extracted into {dest}")
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> int:
    dest = site_packages()
    print(f"Target: {dest}")
    for _name, url in WHEELS.items():
        install_wheel(url, dest)

    from packaging import version  # noqa: F401
    import typing_extensions  # noqa: F401

    print("OK: packaging.version and typing_extensions import successfully")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
