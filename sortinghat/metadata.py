"""Optional media metadata enrichment (EXIF, ID3). Requires sortinghat[media]."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from sortinghat.scanner import FileMetadata

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".tiff",
    ".tif",
    ".webp",
    ".heic",
    ".heif",
    ".raw",
    ".dng",
}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".wma", ".opus", ".amr"}


def _parse_exif_datetime(value: str) -> Optional[float]:
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).timestamp()
        except ValueError:
            continue
    return None


def enrich_image_metadata(path: Path) -> dict[str, object]:
    try:
        from PIL import Image
        from PIL.ExifTags import Base as ExifBase
    except ImportError:
        return {}

    result: dict[str, object] = {"media_type": "image"}
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            if not exif:
                return result
            dt_raw = exif.get(ExifBase.DateTimeOriginal) or exif.get(ExifBase.DateTime)
            if isinstance(dt_raw, bytes):
                dt_raw = dt_raw.decode("utf-8", errors="ignore")
            if isinstance(dt_raw, str):
                captured = _parse_exif_datetime(dt_raw)
                if captured is not None:
                    result["captured_date"] = captured
            model = exif.get(ExifBase.Model)
            if isinstance(model, bytes):
                model = model.decode("utf-8", errors="ignore")
            if isinstance(model, str) and model.strip():
                result["camera_model"] = model.strip()
    except OSError as exc:
        logger.debug("EXIF read failed for %s: %s", path, exc)
    return result


def enrich_audio_metadata(path: Path) -> dict[str, object]:
    try:
        import mutagen
    except ImportError:
        return {}

    result: dict[str, object] = {"media_type": "audio"}
    try:
        meta = mutagen.File(path, easy=True)
        if meta is None:
            return result
        artist = meta.get("artist")
        album = meta.get("album")
        date = meta.get("date") or meta.get("year")
        if artist and artist[0]:
            result["artist"] = str(artist[0])
        if album and album[0]:
            result["album"] = str(album[0])
        if date and date[0]:
            year_str = str(date[0])[:4]
            try:
                result["captured_date"] = datetime(int(year_str), 1, 1).timestamp()
            except ValueError:
                pass
    except Exception as exc:  # noqa: BLE001
        logger.debug("ID3 read failed for %s: %s", path, exc)
    return result


def enrich_file_metadata(file: FileMetadata) -> FileMetadata:
    """Return a copy of FileMetadata with optional media fields populated."""
    ext = file.extension
    updates: dict[str, object] = {}

    if ext in IMAGE_EXTENSIONS:
        updates.update(enrich_image_metadata(file.path))
    elif ext in AUDIO_EXTENSIONS:
        updates.update(enrich_audio_metadata(file.path))

    if not updates:
        return file

    from dataclasses import replace

    return replace(
        file,
        media_type=updates.get("media_type", file.media_type),
        captured_date=updates.get("captured_date", file.captured_date),
        artist=updates.get("artist", file.artist),
        album=updates.get("album", file.album),
        camera_model=updates.get("camera_model", file.camera_model),
    )


def enrich_files(files: list[FileMetadata], *, enabled: bool = True) -> list[FileMetadata]:
    if not enabled:
        return files
    return [enrich_file_metadata(f) for f in files]
