from __future__ import annotations

import os
import sys
from pathlib import Path


def project_root() -> Path:
    """
    Repository / bundle root (parent of the `sortinghat` package).

    PyInstaller sets sys._MEIPASS to the extracted bundle root.
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)

    return Path(__file__).resolve().parent.parent


def config_path(name: str) -> Path:
    """
    Resolve a config file (rules.json, defaults.json).

    Search order:
      1. SORTINGHAT_CONFIG_DIR environment variable
      2. config/ at repository root (local overrides while developing)
      3. sortinghat/data/ (shipped defaults)
    """
    env_dir = os.environ.get("SORTINGHAT_CONFIG_DIR")
    if env_dir:
        candidate = Path(env_dir).expanduser() / name
        if candidate.is_file():
            return candidate

    repo_config = project_root() / "config" / name
    if repo_config.is_file():
        return repo_config

    bundled = Path(__file__).resolve().parent / "data" / name
    return bundled
