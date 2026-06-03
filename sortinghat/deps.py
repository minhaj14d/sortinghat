from __future__ import annotations

import sys
from typing import List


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
        ("numpy", _check_import("numpy")),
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

    try:
        import pypdf  # noqa: F401
    except ImportError as exc:
        problems.append(f"pypdf: {exc}")

    return problems


def verify_media_stack() -> List[str]:
    problems: List[str] = []
    for label, mod in (("Pillow", "PIL"), ("mutagen", "mutagen")):
        err = _check_import(mod)
        if err:
            problems.append(f"{label}: {err}")
    return problems


def format_repair_hint() -> str:
    venv_python = sys.executable
    return (
        "Your Python environment has missing or broken packages.\n\n"
        "From the project folder, run:\n"
        f'  "{venv_python}" -m pip install -e ".[ai]"\n'
        "For media metadata (EXIF/ID3):\n"
        f'  "{venv_python}" -m pip install -e ".[media]"\n'
        "If pip itself fails, recreate the venv (free disk space first):\n"
        "  python -m venv .venv --clear\n"
        "  .venv\\Scripts\\activate\n"
        "  pip install -e .\n"
        "  pip install -e \".[gui]\"\n"
    )


def ensure_ai_stack() -> None:
    from sortinghat.errors import DependencyError

    problems = verify_ai_stack()
    if problems:
        detail = "\n  - ".join([""] + problems)
        raise DependencyError(
            f"SortingHat cannot load the local AI stack (install sortinghat[ai]):{detail}\n\n"
            f"{format_repair_hint()}"
        )


def ensure_media_stack() -> None:
    from sortinghat.errors import DependencyError

    problems = verify_media_stack()
    if problems:
        detail = "\n  - ".join([""] + problems)
        raise DependencyError(
            f"Media metadata requires sortinghat[media]:{detail}\n\n{format_repair_hint()}"
        )
