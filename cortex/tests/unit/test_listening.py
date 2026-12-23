"""Whether somebody is on a call is asked of macOS, which says which programs listen."""

from __future__ import annotations

import struct
import sys
from collections.abc import Mapping
from types import SimpleNamespace

import pytest

from cortex.libs.utils import listening
from cortex.libs.utils.this_mac import ThisMac

SYSTEM, MICROPHONE, SPEAKER, IN_ONE = 1, 71, 72, 73
"""The last one is a headset that plays and records as one device."""


class Sound:
    """CoreAudio on a Mac that is played. ``programs`` says of each whether it listens."""

    def __init__(
        self, *, runs: tuple[int, ...] = (), programs: Mapping[str, bool] | None = None,
        usual: int = MICROPHONE,
    ) -> None:  # fmt: skip
        self.asked: list[str] = []
        self.names = {1_000 + n: name for n, name in enumerate(programs or {})}
        self.released: list[str] = []
        self.has: dict[tuple[int, str], bytes] = {
            (SYSTEM, "dev#"): _whole(MICROPHONE, SPEAKER, IN_ONE), (SYSTEM, "dIn "): _whole(usual),
            **{(device, "gone"): _whole(device in runs) for device in (MICROPHONE, SPEAKER, IN_ONE)},
        }
        if programs is not None:
            self.has[SYSTEM, "prs#"] = _whole(*range(100, 100 + len(programs)))
            for n, listens in enumerate(programs.values()):
                self.has[100 + n, "piri"] = _whole(listens)
                self.has[100 + n, "pbid"] = struct.pack("=Q", 1_000 + n)

    def install(self, patch: pytest.MonkeyPatch) -> None:
        def size(thing: int, where: str, *_: object) -> tuple[int, int]:
            self.asked.append(where)
            found = self.has.get((thing, where))
            return (0x77686F3F, 0) if found is None else (0, len(found))

        def data(thing: int, where: str, _: int, __: object, room: int, ___: object) -> tuple[int, int, bytes]:
            return 0, room, self.has[thing, where]

        patch.setattr(sys, "platform", "darwin")
        patch.setitem(sys.modules, "CoreAudio", SimpleNamespace(
            AudioObjectPropertyAddress=lambda what, *_: what.to_bytes(4, "big").decode(),
            AudioObjectGetPropertyDataSize=size, AudioObjectGetPropertyData=data,
        ))  # fmt: skip
        patch.setitem(sys.modules, "objc", SimpleNamespace(
            NULL=None, objc_object=lambda c_void_p: self.names[c_void_p]
        ))  # fmt: skip
        patch.setitem(
            sys.modules, "CoreFoundation", SimpleNamespace(CFRelease=self.released.append)
        )


def _whole(*numbers: int) -> bytes:
    return struct.pack(f"={len(numbers)}I", *numbers)


ZOOM, MUSIC, FLOW = "us.zoom.xos", "com.apple.Music", "com.electron.wispr-flow.helper"


@pytest.mark.parametrize(
    ("what", "sound", "answer"),
    [
        ("nothing runs", Sound(programs={ZOOM: False}), False),
        ("a call", Sound(runs=(MICROPHONE,), programs={MUSIC: False, ZOOM: True}), True),
        ("a call through another microphone", Sound(runs=(IN_ONE,), programs={ZOOM: True}), True),
        ("music in a headset with a microphone", Sound(
            runs=(IN_ONE,), programs={MUSIC: False}, usual=IN_ONE,
        ), False),
        ("dictation", Sound(runs=(MICROPHONE,), programs={FLOW: True, MUSIC: False}), False),
        ("dictation during a call", Sound(runs=(MICROPHONE,), programs={FLOW: True, ZOOM: True}), True),
        ("a program without a name", Sound(runs=(MICROPHONE,), programs={"": True}), True),
        ("an older macOS, on a call", Sound(runs=(MICROPHONE,)), True),
        ("an older macOS, with music", Sound(runs=(SPEAKER,)), False),
        ("an older macOS, and no microphone", Sound(runs=(SPEAKER,), usual=0), False),
    ],
)  # fmt: skip
def test_who_is_on_a_call(
    monkeypatch: pytest.MonkeyPatch, what: str, sound: Sound, answer: bool
) -> None:
    sound.install(monkeypatch)
    assert ThisMac().microphone_in_use() is answer, what
    assert len(sound.released) == len(listening.listeners() or ()), "every name is given back"


def test_while_nothing_runs_no_program_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """That question takes forty times as long, and it is asked every few seconds."""

    sound = Sound(programs=dict.fromkeys(("a", "b", "c"), False))
    sound.install(monkeypatch)
    assert listening.listeners() == frozenset()
    assert set(sound.asked) == {"dev#", "gone"}


def test_a_program_that_has_ended_listens_no_more(monkeypatch: pytest.MonkeyPatch) -> None:
    sound = Sound(runs=(MICROPHONE,), programs={ZOOM: True, MUSIC: False})
    del sound.has[100, "piri"], sound.has[101, "piri"]
    sound.install(monkeypatch)
    assert listening.listeners() == frozenset()


def test_where_nobody_can_tell_there_is_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert listening.listeners() is None and ThisMac().microphone_in_use() is False


@pytest.mark.skipif(sys.platform != "darwin", reason="there is no CoreAudio elsewhere")
def test_this_mac_answers() -> None:
    assert listening.listeners() is not None or listening.the_usual_microphone_runs() is not None
