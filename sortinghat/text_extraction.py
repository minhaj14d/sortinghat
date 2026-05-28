from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
DOCX_EXTENSIONS = {".docx"}
PDF_EXTENSIONS = {".pdf"}


def extract_text_for_semantic(path: Path, max_chars: int = 4000) -> Optional[str]:
    """
    Extract text from lightweight document formats for semantic classification.
    """
    ext = path.suffix.lower()

    try:
        if ext in TEXT_EXTENSIONS:
            return _read_text_file(path, max_chars)
        if ext in DOCX_EXTENSIONS:
            return _read_docx_file(path, max_chars)
        if ext in PDF_EXTENSIONS:
            return _read_pdf_file(path, max_chars)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to extract text from %s: %s", path.name, exc)

    return None


def _read_text_file(path: Path, max_chars: int) -> str:
    text_chunks: list[str] = []
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            text_chunks.append(line.strip())
            if sum(len(x) for x in text_chunks) > max_chars:
                break
    return "\n".join(text_chunks)[:max_chars]


def _read_docx_file(path: Path, max_chars: int) -> str:
    try:
        from docx import Document  # type: ignore[import-untyped]
    except ImportError as exc:
        if "typing_extensions" in str(exc):
            raise ImportError(
                "python-docx needs typing-extensions. Run: pip install typing-extensions>=4.12"
            ) from exc
        raise

    doc = Document(str(path))
    chunks = [p.text for p in doc.paragraphs if p.text]
    return "\n".join(chunks)[:max_chars]


def _read_pdf_file(path: Path, max_chars: int) -> str:
    from PyPDF2 import PdfReader

    try:
        reader = PdfReader(str(path), strict=False)
    except TypeError:
        reader = PdfReader(str(path))

    chunks: list[str] = []
    for page in reader.pages:
        try:
            content = page.extract_text()
        except (AttributeError, TypeError, KeyError, ValueError):
            continue
        if not content or not isinstance(content, str):
            continue
        text = content.strip()
        if text:
            chunks.append(text)
        if sum(len(x) for x in chunks) > max_chars:
            break

    if not chunks:
        return ""

    return "\n".join(chunks)[:max_chars]
