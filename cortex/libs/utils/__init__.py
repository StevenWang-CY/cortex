"""Small things that everybody may use. The names below are those that the settings and the first
run of the older desktop app ask for here."""

from cortex.libs.utils.platform import (
    CameraPermissionState,
    check_accessibility_permission,
    check_camera_permission,
    get_camera_permission_state,
    request_camera_permission,
)

__all__ = [
    "CameraPermissionState",
    "check_accessibility_permission",
    "check_camera_permission",
    "get_camera_permission_state",
    "request_camera_permission",
]
