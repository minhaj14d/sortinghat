from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path


def clean_filename(stem: str) -> str:
    """
    Remove junk tokens case-insensitively: ["copy", "(1)", "final", "new", "updated"]
    and cleanup double spacing, hyphens, and underscores.
    """
    junk = ["copy", "final", "new", "updated"]

    # Remove number patterns in parenthesis or brackets e.g. (1), [2], (33)
    stem = re.sub(r"[\(\[\{]\d+[\)\]\}]", "", stem)

    # Remove junk words surrounded by spaces/hyphens/underscores
    for token in junk:
        # Whole word matching with word boundaries or separator boundaries
        stem = re.sub(rf"\b{token}\b", "", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"_{token}_", "_", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"-{token}-", "-", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"_{token}\b", "", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"\b{token}_", "", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"-{token}\b", "", stem, flags=re.IGNORECASE)
        stem = re.sub(rf"\b{token}-", "", stem, flags=re.IGNORECASE)

    # Clean double spaces, underscores, and hyphens
    stem = re.sub(r"\s+", " ", stem)
    stem = re.sub(r"__+", "_", stem)
    stem = re.sub(r"--+", "-", stem)

    # Trim leading/trailing separators and whitespace
    stem = stem.strip(" _-")

    # If empty, fallback to unnamed
    if not stem:
        stem = "unnamed"

    return stem


def make_safe_filename(name: str) -> str:
    """
    Sanitize filename by replacing characters that are invalid on Windows/Linux filesystems
    with underscores.
    """
    invalid_chars = r'[\\/:*?"<>|]'
    safe_name = re.sub(invalid_chars, "_", name)
    safe_name = re.sub(r"\s+", " ", safe_name)
    safe_name = re.sub(r"__+", "_", safe_name)
    safe_name = re.sub(r"--+", "-", safe_name)
    return safe_name.strip(" _-")


def suggest_iso_rename(path: Path) -> str:
    """
    Suggests an ISO date format prefix for the filename:
    - Use YYYY-MM-DD_HH-MM-SS_filename.ext if mtime/timestamp is available.
    - If no timestamp exists, use YYYY-MM_UNKNOWN_filename.ext.
    """
    try:
        if path.exists():
            mtime = path.stat().st_mtime
            dt = datetime.fromtimestamp(mtime)
            timestamp = dt.strftime("%Y-%m-%d_%H-%M-%S")
        else:
            # If path does not exist on disk, we fallback
            dt = datetime.now()
            timestamp = dt.strftime("%Y-%m") + "_UNKNOWN"
    except Exception:
        dt = datetime.now()
        timestamp = dt.strftime("%Y-%m") + "_UNKNOWN"

    clean_stem = clean_filename(path.stem)
    safe_stem = make_safe_filename(clean_stem)
    return f"{timestamp}_{safe_stem}{path.suffix}"
