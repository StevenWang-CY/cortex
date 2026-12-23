"""Which programs listen to a microphone, as macOS tells anybody who asks.

No permission is needed for it, and nothing is heard: the answer is names of programs.
macOS says so from 14.2 on.
"""

from __future__ import annotations

import struct
import sys
from typing import Final

_SYSTEM: Final = 1
_EVERYWHERE: Final = "glob"
_DEVICES, _USUAL, _RUNS = "dev#", "dIn ", "gone"
_PROGRAMS, _LISTENS, _NAME = "prs#", "piri", "pbid"
"""CoreAudio's names for what can be asked. Its binding does not have the newer ones."""

DICTATION: Final = (
    "com.apple.CoreSpeech", "com.apple.SpeechRecognitionCore", "com.apple.assistantd",
    "com.apple.inputmethod", "com.electron.wispr-flow", "com.goodsnooze.MacWhisper",
    "com.prakashjoshipax.VoiceInk", "com.superduper.superwhisper", "com.talonvoice.Talon",
)
"""Programs that turn speech into text, by how their names begin. Whoever talks to one of
them is alone with it, perhaps all day."""


def listeners() -> frozenset[str] | None:
    """The bundle names of the programs that listen now, or ``None`` if nobody can tell.

    A device that plays and records in one runs as soon as there is music, so whether one
    runs answers nothing. It only saves the longer question while none does.
    """

    if sys.platform != "darwin":
        return None
    try:
        if not any(_number(device, _RUNS) for device in _numbers(_SYSTEM, _DEVICES)):
            return frozenset()
        programs = _numbers(_SYSTEM, _PROGRAMS)
        return frozenset(_text(one, _NAME) for one in programs if _number(one, _LISTENS))
    except (ImportError, LookupError):
        return None


def the_usual_microphone_runs() -> bool | None:
    """All that older versions of macOS say, and they say it of music too, if the microphone
    is in the same device as the loudspeaker."""

    if sys.platform != "darwin":
        return None
    try:
        return any(_number(device, _RUNS) for device in _numbers(_SYSTEM, _USUAL) if device)
    except (ImportError, LookupError):
        return None


def _read(thing: int, what: str) -> bytes:
    import CoreAudio
    import objc

    where = CoreAudio.AudioObjectPropertyAddress(_code(what), _code(_EVERYWHERE), 0)
    failed, size = CoreAudio.AudioObjectGetPropertyDataSize(thing, where, 0, objc.NULL, None)
    if not failed:
        failed, size, found = CoreAudio.AudioObjectGetPropertyData(
            thing, where, 0, objc.NULL, size, None
        )
    if failed:
        raise LookupError(what)
    return bytes(found)[:size]


def _numbers(thing: int, what: str) -> tuple[int, ...]:
    found = _read(thing, what)
    return struct.unpack(f"={len(found) // 4}I", found)


def _number(thing: int, what: str) -> int:
    """A program that has ended since, or a device that was unplugged, runs no more."""

    try:
        return next(iter(_numbers(thing, what)), 0)
    except LookupError:
        return 0


def _text(thing: int, what: str) -> str:
    import objc
    from CoreFoundation import CFRelease

    try:
        (address,) = struct.unpack("=Q", _read(thing, what))
    except LookupError:
        return ""
    if not address:
        return ""
    found = objc.objc_object(c_void_p=address)
    text = str(found)
    CFRelease(found)
    return text


def _code(name: str) -> int:
    return int.from_bytes(name.encode("ascii"), "big")


__all__ = ["DICTATION", "listeners", "the_usual_microphone_runs"]
