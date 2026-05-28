from __future__ import annotations

import platform
from enum import Enum
from typing import Set


class PlatformHint(str, Enum):
    """Where files commonly come from; used for optional app-based sorting."""

    WINDOWS = "windows"
    LINUX = "linux"
    ANDROID = "android"
    MACOS = "macos"
    OTHER = "other"


def detect_host_platform() -> PlatformHint:
    system = platform.system().lower()
    if system == "windows":
        return PlatformHint.WINDOWS
    if system == "linux":
        return PlatformHint.LINUX
    if system == "darwin":
        return PlatformHint.MACOS
    return PlatformHint.OTHER


# Extensions often seen when syncing phones or downloading on mobile/desktop
ANDROID_EXTENSIONS: Set[str] = {
    ".apk",
    ".aab",
    ".obb",
    ".xapk",
    ".apks",
}

LINUX_PACKAGE_EXTENSIONS: Set[str] = {
    ".deb",
    ".rpm",
    ".appimage",
    ".snap",
    ".flatpak",
}

WINDOWS_EXTENSIONS: Set[str] = {
    ".exe",
    ".msi",
    ".msix",
    ".bat",
    ".cmd",
    ".ps1",
    ".reg",
    ".lnk",
}

MACOS_EXTENSIONS: Set[str] = {
    ".dmg",
    ".pkg",
    ".app",
    ".ipa",
}
