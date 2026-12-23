"""Which cameras there are, and which of them is opened.

It is the one that is built in, unless the person has chosen another by the identifier that
macOS gives it. A place in a list is never used: the list changes whenever a phone wakes up.

A phone is never taken. It would wake up, and it is not where the person sits. Its camera
calls itself a camera of the Mac, an external one or a phone's, depending on what the program
says of itself, and its view of the desk does not even admit to belong to a phone. So each
sign alone is enough to leave a camera out, and it is looked for once more when the camera is
open.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

PHONES = ("iphone", "ipad", "ipod", "continuity", "deskview")
"""In the name of a camera, its model or its kind."""


@dataclass(frozen=True, slots=True)
class Found:
    """A camera that can be chosen."""

    id: str
    """The same after a restart, and on every port. It never goes into a log."""
    name: str
    built_in: bool


def cameras() -> list[Found]:
    """Those that a person can choose from, the built-in ones first."""

    found = [
        Found(str(device.uniqueID()), str(device.localizedName()), _built_in(device))
        for device in _devices(others=True)
    ]
    return sorted(found, key=lambda camera: (not camera.built_in, camera.name))


def choose(chosen: str | None) -> Any | None:
    """macOS's object for the camera to open, or ``None`` if there is none.

    If the chosen one is not there, somebody has left it at the desk, and the built-in one is
    in front of them.
    """

    if chosen:
        for device in _devices(others=True):
            if str(device.uniqueID()) == chosen:
                return device
    return next((device for device in _devices(others=False) if _built_in(device)), None)


def _devices(*, others: bool) -> Iterator[Any]:
    import AVFoundation as AV

    kinds = [AV.AVCaptureDeviceTypeBuiltInWideAngleCamera]
    if others:
        # The first of the two names is older than macOS 14, and the second means the same.
        names = "AVCaptureDeviceTypeExternalUnknown", "AVCaptureDeviceTypeExternal"
        kinds += [getattr(AV, name) for name in names if hasattr(AV, name)]
    discover = AV.AVCaptureDeviceDiscoverySession
    session = discover.discoverySessionWithDeviceTypes_mediaType_position_(
        kinds, AV.AVMediaTypeVideo, AV.AVCaptureDevicePositionUnspecified
    )
    for device in session.devices():
        if not of_a_phone(device):
            yield device


def of_a_phone(device: Any) -> bool:
    """Whether anything about this camera speaks of a phone or a tablet."""

    if hasattr(device, "isContinuityCamera") and device.isContinuityCamera():
        return True
    said = f"{device.localizedName()} {device.modelID()} {device.deviceType()}".lower()
    return any(phone in said for phone in PHONES)


def _built_in(device: Any) -> bool:
    return "BuiltIn" in str(device.deviceType())
