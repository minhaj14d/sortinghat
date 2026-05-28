from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .scanner import FileMetadata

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
        # Normalize extensions to lowercase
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
    Implements the rule-based part of the classification.

    Modes:
      - file_type
      - date
      - app
      - size
      - semantic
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
        office_exts = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}
        image_exts = {".psd", ".ai", ".indd"}
        browser_exts = {".html", ".htm"}
        dev_exts = {".py", ".js", ".ts", ".tsx", ".jsx", ".csproj", ".sln"}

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
        """
        Classify a single file according to user-selected modes.

        Returns tags and a target subfolder (relative path under the
        destination root). When multiple modes are enabled, the subfolder
        is built hierarchically in a consistent order.
        """
        tags: List[str] = []
        subfolders: List[str] = []

        ext = file.extension

        # File type mapping from rules.json
        if "file_type" in modes:
            category = self.rules.category_for_extension(ext) or "Other"
            tags.append(f"type:{category}")
            subfolders.append(category)

        # Date-based organization
        if "date" in modes:
            from datetime import datetime

            dt = datetime.fromtimestamp(file.modified_time)
            year = str(dt.year)
            month = f"{dt.month:02d}"
            tags.append(f"date:{year}-{month}")
            subfolders.extend([year, month])

        # App-based mapping
        if "app" in modes:
            app = self.extension_to_app(ext)
            tags.append(f"app:{app}")
            subfolders.append(app)

        # Size-based buckets
        if "size" in modes:
            bucket = self.size_bucket(file.size_bytes)
            tags.append(f"size:{bucket}")
            subfolders.append(bucket)

        # Semantic topic
        if "semantic" in modes and semantic_label:
            tags.append(f"semantic:{semantic_label}")
            subfolders.append(semantic_label)

        if not subfolders:
            subfolder = "Uncategorized"
        else:
            subfolder = "/".join(subfolders)

        return ClassificationResult(file=file, tags=tags, target_subfolder=subfolder)

