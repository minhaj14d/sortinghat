from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from sortinghat.platforms import (
    ANDROID_EXTENSIONS,
    LINUX_PACKAGE_EXTENSIONS,
    MACOS_EXTENSIONS,
    WINDOWS_EXTENSIONS,
)
from sortinghat.scanner import FileMetadata

logger = logging.getLogger(__name__)


@dataclass
class RuleConfig:
    categories: Mapping[str, Sequence[str]] = field(default_factory=dict)

    @classmethod
    def from_json(cls, path: Path) -> "RuleConfig":
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            logger.warning("Rules configuration not found at %s", path)
            return cls()
        except json.JSONDecodeError as exc:
            logger.error("Failed to parse rules JSON: %s", exc)
            return cls()

        categories = data.get("categories", {})
        norm_categories: Dict[str, List[str]] = {}
        for name, exts in categories.items():
            norm_categories[name] = [e.lower() for e in exts]
        return cls(categories=norm_categories)

    def category_for_extension(self, extension: str) -> Optional[str]:
        ext = extension.lower()
        for category, exts in self.categories.items():
            if ext in exts:
                return category
        return None


@dataclass
class ClassificationResult:
    file: FileMetadata
    tags: List[str]
    target_subfolder: str


class RuleBasedClassifier:
    """
    Rule-based classification: file type, date, app/source, size, semantic label.
    """

    def __init__(self, rules: RuleConfig) -> None:
        self.rules = rules

    @staticmethod
    def size_bucket(size_bytes: int) -> str:
        mb = size_bytes / (1024 * 1024)
        if mb < 10:
            return "Small"
        if mb < 100:
            return "Medium"
        return "Large"

    @staticmethod
    def extension_to_app(ext: str) -> str:
        ext = ext.lower()
        office_exts = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods"}
        image_exts = {".psd", ".ai", ".indd", ".sketch", ".fig"}
        browser_exts = {".html", ".htm", ".mhtml"}
        dev_exts = {
            ".py",
            ".js",
            ".ts",
            ".tsx",
            ".jsx",
            ".csproj",
            ".sln",
            ".go",
            ".rs",
            ".java",
            ".kt",
            ".swift",
        }

        if ext in ANDROID_EXTENSIONS:
            return "Android"
        if ext in LINUX_PACKAGE_EXTENSIONS:
            return "Linux"
        if ext in WINDOWS_EXTENSIONS:
            return "Windows"
        if ext in MACOS_EXTENSIONS:
            return "macOS"
        if ext in office_exts:
            return "Office"
        if ext in image_exts:
            return "Design"
        if ext in browser_exts:
            return "Browser"
        if ext in dev_exts:
            return "Developer"
        return "Other"

    def classify_file(
        self,
        file: FileMetadata,
        modes: Sequence[str],
        semantic_label: Optional[str] = None,
    ) -> ClassificationResult:
        tags: List[str] = []
        subfolders: List[str] = []

        ext = file.extension

        if "file_type" in modes:
            category = self.rules.category_for_extension(ext) or "Other"
            tags.append(f"type:{category}")
            subfolders.append(category)

        if "date" in modes:
            dt = datetime.fromtimestamp(file.effective_date)
            year = str(dt.year)
            month = f"{dt.month:02d}"
            tags.append(f"date:{year}-{month}")
            subfolders.extend([year, month])

        if "app" in modes:
            app = self.extension_to_app(ext)
            tags.append(f"app:{app}")
            subfolders.append(app)

        if "size" in modes:
            bucket = self.size_bucket(file.size_bytes)
            tags.append(f"size:{bucket}")
            subfolders.append(bucket)

        if "semantic" in modes and semantic_label:
            tags.append(f"semantic:{semantic_label}")
            subfolders.append(semantic_label)

        if file.camera_model and "date" in modes:
            tags.append(f"camera:{file.camera_model}")

        if file.artist and file.album:
            tags.append(f"audio:{file.artist}/{file.album}")

        if not subfolders:
            target = "Uncategorized"
        else:
            target = str(Path(*subfolders))

        return ClassificationResult(file=file, tags=tags, target_subfolder=target)
