"""On which system this runs, and where Cortex keeps its small files there."""

from __future__ import annotations

import os
import sys
from enum import StrEnum
from pathlib import Path


class Platform(StrEnum):
    """Supported platforms."""

    MACOS = "macos"
    LINUX = "linux"
    WINDOWS = "windows"
    UNKNOWN = "unknown"


def get_platform() -> Platform:
    """Detect the current operating system."""
    if sys.platform == "darwin":
        return Platform.MACOS
    elif sys.platform.startswith("linux"):
        return Platform.LINUX
    elif sys.platform == "win32":
        return Platform.WINDOWS
    return Platform.UNKNOWN


def is_macos() -> bool:
    """Check if running on macOS."""
    return get_platform() == Platform.MACOS


def get_config_dir() -> Path:
    """
    Get the platform-appropriate configuration directory.

    Returns:
        Path to configuration directory
    """
    platform = get_platform()

    if platform == Platform.MACOS:
        return Path.home() / "Library" / "Application Support" / "Cortex"
    elif platform == Platform.LINUX:
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        if xdg_config:
            return Path(xdg_config) / "cortex"
        return Path.home() / ".config" / "cortex"
    elif platform == Platform.WINDOWS:
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "Cortex"
        return Path.home() / "AppData" / "Roaming" / "Cortex"

    return Path.home() / ".cortex"


__all__ = ["Platform", "get_config_dir", "get_platform", "is_macos"]
