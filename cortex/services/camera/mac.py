"""The facts about this Mac that decide whether the camera may be opened.

macOS answers all of them at once and without a permission, and none of them touches the
camera. Whether Cortex is paused only the daemon knows. If macOS has no answer to one of them,
the question fails, and that speaks against the camera.
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from functools import cache
from typing import Any

from cortex.libs.utils.listening import DICTATION, listeners, the_usual_microphone_runs
from cortex.services.camera.allowed import Permission


class FactsOfThisMac:
    """Asks macOS. What it cannot say, and what it may not notice of a call, it is told by
    whoever has built it."""

    def __init__(self, paused: Callable[[], bool], on_a_call: Callable[[], bool]) -> None:
        self._paused = paused
        self._on_a_call = on_a_call

    def paused(self) -> bool:
        return self._paused()

    def on_a_call(self) -> bool:
        return self._on_a_call() or _somebody_listens()

    def locked(self) -> bool:
        import Quartz

        session = Quartz.CGSessionCopyCurrentDictionary()
        return (
            session is None
            or not session.get("kCGSSessionOnConsoleKey", True)
            or bool(session.get("CGSSessionScreenIsLocked", False))
            or bool(Quartz.CGDisplayIsAsleep(Quartz.CGMainDisplayID()))
        )

    def lid_closed(self) -> bool:
        """A Mac without a lid does not know the word."""

        return bool(_of_the_mac("AppleClamshellState"))

    def in_use(self) -> bool:
        return any(_runs(camera) for camera in _ask(_SYSTEM, _DEVICES))

    def saving_power(self) -> bool:
        import Foundation

        return bool(Foundation.NSProcessInfo.processInfo().isLowPowerModeEnabled())

    def too_warm(self) -> bool:
        import Foundation

        serious = Foundation.NSProcessInfoThermalStateSerious
        return bool(Foundation.NSProcessInfo.processInfo().thermalState() >= serious)

    def battery(self) -> float | None:
        for source in _power_sources():
            if source.get("Type") == "InternalBattery":
                if source.get("Power Source State") != "Battery Power":
                    return None
                return float(source["Current Capacity"]) / float(source["Max Capacity"])
        return None

    def permission(self) -> Permission:
        import AVFoundation as AV

        said = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo)
        if said == AV.AVAuthorizationStatusAuthorized:
            return "granted"
        return "not asked" if said == AV.AVAuthorizationStatusNotDetermined else "refused"


# -- CoreAudio, for a call ------------------------------------------------------


def _somebody_listens() -> bool:
    """Whether a program listens to a microphone, other than one that writes down what it
    hears."""

    who = listeners()
    if who is not None:
        return any(not name.startswith(DICTATION) for name in who)
    runs = the_usual_microphone_runs()  # which is all that an older macOS says
    if runs is None:
        raise LookupError("macOS does not say whether somebody listens")
    return runs


# -- IOKit, for the lid and the battery --------------------------------------


@cache
def _core() -> ctypes.CDLL:
    return _library(
        "CoreFoundation",
        ("CFRelease", None, [_POINTER]),
        ("CFStringCreateWithCString", _POINTER, [_POINTER, ctypes.c_char_p, _NUMBER]),
        ("CFArrayGetCount", ctypes.c_long, [_POINTER]),
        ("CFArrayGetValueAtIndex", _POINTER, [_POINTER, ctypes.c_long]),
    )


@cache
def _iokit() -> ctypes.CDLL:
    return _library(
        "IOKit",
        ("IOServiceMatching", _POINTER, [ctypes.c_char_p]),
        ("IOServiceGetMatchingService", _NUMBER, [_NUMBER, _POINTER]),
        ("IORegistryEntryCreateCFProperty", _POINTER, [_NUMBER, _POINTER, _POINTER, _NUMBER]),
        ("IOObjectRelease", _NUMBER, [_NUMBER]),
        ("IOPSCopyPowerSourcesInfo", _POINTER, []),
        ("IOPSCopyPowerSourcesList", _POINTER, [_POINTER]),
        ("IOPSGetPowerSourceDescription", _POINTER, [_POINTER, _POINTER]),
    )


_POINTER, _NUMBER = ctypes.c_void_p, ctypes.c_uint32
_UTF8 = 0x08000100


def _library(name: str, *functions: tuple[str, Any, list[Any]]) -> ctypes.CDLL:
    library = ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")
    for function, gives, takes in functions:
        each = getattr(library, function)
        each.restype, each.argtypes = gives, takes
    return library


def _as_python(made: int | None) -> Any:
    """What Core Foundation has at this address. Python holds it from now on, too."""

    import objc

    return objc.objc_object(c_void_p=made) if made else None


def _of_the_mac(name: str) -> Any:
    """What the Mac as a whole says about this, or ``None`` if it does not know it."""

    kit, core = _iokit(), _core()
    mac = kit.IOServiceGetMatchingService(0, kit.IOServiceMatching(b"IOPMrootDomain"))
    key = core.CFStringCreateWithCString(None, name.encode(), _UTF8)
    said = kit.IORegistryEntryCreateCFProperty(mac, key, None, 0) if mac else None
    try:
        return _as_python(said)
    finally:
        for made in (key, said):
            if made:
                core.CFRelease(made)
        if mac:
            kit.IOObjectRelease(mac)


def _power_sources() -> list[dict[str, Any]]:
    kit, core = _iokit(), _core()
    known = kit.IOPSCopyPowerSourcesInfo()
    listed = kit.IOPSCopyPowerSourcesList(known) if known else None
    try:
        told = [
            kit.IOPSGetPowerSourceDescription(known, core.CFArrayGetValueAtIndex(listed, i))
            for i in range(core.CFArrayGetCount(listed) if listed else 0)
        ]
        return [dict(_as_python(each)) for each in told if each]
    finally:
        for made in (listed, known):
            if made:
                core.CFRelease(made)


# -- CoreMediaIO, for whether a camera runs anywhere --------------------------


class _Address(ctypes.Structure):
    _fields_ = [
        ("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)
    ]


_SYSTEM = 1
_DEVICES = int.from_bytes(b"dev#")
_RUNNING_SOMEWHERE = int.from_bytes(b"gone")
_EVERYWHERE = int.from_bytes(b"glob")


@cache
def _cameras() -> ctypes.CDLL:
    where, size = ctypes.POINTER(_Address), ctypes.POINTER(_NUMBER)
    ask = [_NUMBER, where, _NUMBER, _POINTER]
    return _library(
        "CoreMediaIO",
        ("CMIOObjectGetPropertyDataSize", ctypes.c_int32, [*ask, size]),
        ("CMIOObjectGetPropertyData", ctypes.c_int32, [*ask, _NUMBER, size, _POINTER]),
    )


def _ask(whom: int, what: int) -> list[int]:
    """The numbers that CoreMediaIO gives as an answer."""

    kit, address, size = _cameras(), _Address(what, _EVERYWHERE, 0), ctypes.c_uint32()
    where = ctypes.byref(address)
    failed = kit.CMIOObjectGetPropertyDataSize(whom, where, 0, None, ctypes.byref(size))
    said, used = (ctypes.c_uint32 * (size.value // 4))(), ctypes.c_uint32()
    if not failed:
        room = size.value
        failed = kit.CMIOObjectGetPropertyData(
            whom, where, 0, None, room, ctypes.byref(used), said
        )
    if failed:
        raise LookupError(f"CoreMediaIO has no answer: {failed}")
    return list(said[: used.value // 4])


def _runs(camera: int) -> bool:
    """One that was unplugged since the question before does not run."""

    try:
        return any(_ask(camera, _RUNNING_SOMEWHERE))
    except LookupError:
        return False
