from __future__ import annotations

import sys
from typing import List, Tuple


def _check_import(module: str, attr: str | None = None) -> str | None:
    try:
        mod = __import__(module)
        if attr and not hasattr(mod, attr):
            return f"{module} is installed but missing {attr!r} (corrupt install)"
    except ImportError as exc:
        return str(exc)
    return None


def verify_ai_stack() -> List[str]:
    """
    Validate imports needed for semantic mode and document text extraction.
    Returns human-readable problem descriptions (empty if OK).
    """
    problems: List[str] = []

    for label, err in (
        ("packaging", _check_import("packaging", "version")),
        ("typing_extensions", _check_import("typing_extensions")),
    ):
        if err:
            problems.append(f"{label}: {err}")

    try:
        from packaging import version as packaging_version  # noqa: F401

        packaging_version.parse("1.0")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"packaging.version: {exc}")

    try:
        from sentence_transformers import SentenceTransformer  # noqa: F401
    except ImportError as exc:
        problems.append(f"sentence-transformers: {exc}")

    return problems


def format_repair_hint() -> str:
    venv_python = sys.executable
    return (
        "Your Python environment has missing or broken packages.\n\n"
        "From the project folder, run:\n"
        f'  "{venv_python}" -m pip install --upgrade --force-reinstall '
        '"packaging>=24.0,<26" "typing-extensions>=4.12"\n'
        "If pip itself fails, recreate the venv (free disk space first):\n"
        "  python -m venv .venv --clear\n"
        "  .venv\\Scripts\\activate\n"
        "  pip install -e .\n"
        "  pip install -r requirements-gui.txt\n"
    )


def ensure_ai_stack() -> None:
    problems = verify_ai_stack()
    if problems:
        detail = "\n  - ".join([""] + problems)
        raise RuntimeError(
            f"SortingHat cannot load the local AI stack:{detail}\n\n{format_repair_hint()}"
        )
