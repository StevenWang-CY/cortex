"""On which system this runs, where Cortex keeps its small files there, and what macOS says of
its permission for the camera."""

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


class CameraPermissionState(StrEnum):
    """Portable names for macOS AVFoundation authorization states."""

    AUTHORIZED = "authorized"
    NOT_DETERMINED = "not_determined"
    RESTRICTED = "restricted"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"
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


def check_accessibility_permission() -> bool:
    """
    Check if the application has accessibility permissions (macOS).

    Cortex needs none any more. The first run of the older desktop app still asks.

    Returns:
        True if permission is granted or not required
    """
    if not is_macos():
        return True

    try:
        # pyobjc is only available on macOS
        from ApplicationServices import AXIsProcessTrusted

        # pyobjc is untyped (returns Any); coerce to a real bool so the
        # declared ``-> bool`` return type holds under mypy --strict.
        return bool(AXIsProcessTrusted())
    except ImportError:
        # If pyobjc isn't installed, assume permission is granted
        return True
    except Exception:
        # On error, assume we don't have permission
        return False


def get_camera_permission_state() -> CameraPermissionState:
    """Return the current camera authority without requesting access."""

    if not is_macos():
        return CameraPermissionState.AUTHORIZED

    try:
        import AVFoundation

        status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeVideo
        )
    except ImportError:
        return CameraPermissionState.UNAVAILABLE
    except Exception:
        return CameraPermissionState.UNKNOWN

    try:
        numeric_status = int(status)
    except (TypeError, ValueError):
        return CameraPermissionState.UNKNOWN
    return {
        0: CameraPermissionState.NOT_DETERMINED,
        1: CameraPermissionState.RESTRICTED,
        2: CameraPermissionState.DENIED,
        3: CameraPermissionState.AUTHORIZED,
    }.get(numeric_status, CameraPermissionState.UNKNOWN)


def check_camera_permission() -> bool:
    """
    Check if the application has camera permissions (macOS).

    Returns:
        True if permission is granted or not required
    """
    state = get_camera_permission_state()
    # Preserve the historical best-effort behavior when the AVFoundation
    # bridge is unavailable. OpenCV remains the final capability check.
    return state in {
        CameraPermissionState.AUTHORIZED,
        CameraPermissionState.UNAVAILABLE,
    }


def request_camera_permission() -> None:
    """
    Request camera permission (macOS).

    This is a non-blocking request. The user will see a system dialog.
    """
    if not is_macos():
        return

    try:
        import AVFoundation

        AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            AVFoundation.AVMediaTypeVideo,
            lambda granted: None,
        )
    except ImportError:
        pass
    except Exception:
        pass
