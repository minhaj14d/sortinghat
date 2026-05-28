from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PyPDF2 import PdfReader
from docx import Document  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)


TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
DOCX_EXTENSIONS = {".docx"}
PDF_EXTENSIONS = {".pdf"}


def extract_text_for_semantic(path: Path, max_chars: int = 4000) -> Optional[str]:
    """
    Extract text content from a file for semantic classification.

    Only supports lightweight text-readable formats to keep processing
    fast on CPU-only machines.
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
        logger.warning("Failed to extract text from %s: %s", path, exc)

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
    doc = Document(str(path))
    chunks = [p.text for p in doc.paragraphs if p.text]
    text = "\n".join(chunks)
    return text[:max_chars]


def _read_pdf_file(path: Path, max_chars: int) -> str:
    reader = PdfReader(str(path))
    chunks: list[str] = []
    for page in reader.pages:
        try:
            content = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            content = ""
        if content:
            chunks.append(content.strip())
        if sum(len(x) for x in chunks) > max_chars:
            break
    return "\n".join(chunks)[:max_chars]

