"""Whether this account of the Mac has a Keychain, and whether it is open. Nobody is asked anything
to find that out.

Whoever writes where there is none has macOS put "Keychain Not Found" in front of the person, and
the button under it takes all their passwords away. A home that somebody has made up for a trial has
none, and of such a home macOS is not even asked: what is not there to be seen is not there.
"""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Any, Final, Literal

State = Literal["open", "locked", "none"]

_SIGNS_OF_ONE: Final = ("Keychains/login.keychain-db", "Preferences/com.apple.security.plist")
"""In the Library of a home: the usual Keychain, or the note that another one is in use."""
_FRAMEWORKS: Final = "/System/Library/Frameworks"
_NONE: Final = frozenset({-25307, -25294})
"""``errSecNoDefaultKeychain`` and ``errSecNoSuchKeychain``: none is named, or the one that is named
does not exist."""
_UNLOCKED: Final = 1
"""``kSecUnlockStateStatus``, among the bits of a state."""


def state() -> State:
    """If macOS says anything else than that there is none, or that it is locked, it is taken for
    open: what is wrong with it then shows when somebody writes."""

    library = Path.home() / "Library"
    if not any((library / sign).exists() for sign in _SIGNS_OF_ONE):
        return "none"
    security = _security()
    keychain, bits = ctypes.c_void_p(), ctypes.c_uint32(_UNLOCKED)
    said = security.SecKeychainCopyDefault(ctypes.byref(keychain))
    if not said:
        said = security.SecKeychainGetStatus(keychain, ctypes.byref(bits))
        security.CFRelease(keychain)
    if said in _NONE:
        return "none"
    return "open" if said or bits.value & _UNLOCKED else "locked"


def _security() -> Any:
    """What macOS has for these questions, and for letting go of what they bring."""

    security: Any = ctypes.CDLL(f"{_FRAMEWORKS}/Security.framework/Security")
    security.SecKeychainCopyDefault.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    security.SecKeychainCopyDefault.restype = ctypes.c_int32
    security.SecKeychainGetStatus.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    security.SecKeychainGetStatus.restype = ctypes.c_int32
    security.CFRelease = ctypes.CDLL(f"{_FRAMEWORKS}/CoreFoundation.framework/CoreFoundation").CFRelease
    security.CFRelease.argtypes, security.CFRelease.restype = [ctypes.c_void_p], None
    return security


__all__ = ["State", "state"]
