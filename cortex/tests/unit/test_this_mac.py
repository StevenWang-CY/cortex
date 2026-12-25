"""What macOS is asked, and that nothing goes wrong if it has no answer."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from cortex.libs.utils import this_mac
from cortex.libs.utils.this_mac import ThisMac

QUESTIONS = (
    "since_input", "since_hands", "in_use", "in_front", "listeners", "others_see_it",
    "is_covered", "something_plays", "front_plays",
)  # fmt: skip
NO_ANSWER = (None, None, False, "", frozenset(), False, False, False, False)
on_a_mac = pytest.mark.skipif(sys.platform != "darwin", reason="there is no macOS to ask")


def answers(mac: ThisMac) -> tuple[Any, ...]:
    return tuple(getattr(mac, question)() for question in QUESTIONS)


FINDER = "com.apple.finder"
"""It runs wherever somebody is logged in."""


@pytest.fixture
def quartz(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """One display, a session of this user, and no windows."""

    session = {"kCGSSessionOnConsoleKey": True}
    box = SimpleNamespace(
        origin=SimpleNamespace(x=0, y=0), size=SimpleNamespace(width=1512, height=982)
    )
    quartz = SimpleNamespace(
        kCGEventSourceStateHIDSystemState=1, kCGAnyInputEventType=0,
        kCGEventKeyDown=10, kCGEventLeftMouseDown=1, kCGEventRightMouseDown=3,
        kCGEventOtherMouseDown=25, kCGEventScrollWheel=22,
        kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16,
        kCGNullWindowID=0, kCGWindowLayer="layer", kCGWindowBounds="bounds",
        since={0: 0.5, 10: 40.0, 1: 7.0, 3: 90.0, 25: 90.0, 22: 60.0}, asked=[],
        session=session, asleep=False, displays={1: box}, mirrored=set(), taken=set(), windows=[],
    )  # fmt: skip

    def since(state: int, kind: int) -> float:
        quartz.asked.append((state, kind))
        return float(quartz.since[kind])

    quartz.CGEventSourceSecondsSinceLastEventType = since
    quartz.CGSessionCopyCurrentDictionary = lambda: quartz.session
    quartz.CGMainDisplayID = lambda: 1
    quartz.CGDisplayIsAsleep = lambda display: quartz.asleep
    quartz.CGGetActiveDisplayList = lambda most, *_: (0, tuple(quartz.displays), 1)
    quartz.CGDisplayIsInMirrorSet = lambda display: display in quartz.mirrored
    quartz.CGDisplayIsCaptured = lambda display: display in quartz.taken
    quartz.CGDisplayBounds = lambda display: quartz.displays[display]
    quartz.CGWindowListCopyWindowInfo = lambda options, relative_to: quartz.windows
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    return quartz


@on_a_mac
def test_this_very_mac_answers_every_question() -> None:
    *said, mirrored, covered, plays, in_front = answers(ThisMac())
    assert [type(answer) for answer in said[:4]] == [float, float, bool, str]
    assert said[4] is None or isinstance(said[4], frozenset)
    assert {type(answer) for answer in (mirrored, covered, plays, in_front)} == {bool}
    name, opens = ThisMac().about(FINDER)
    assert name and opens == "neither", "whatever it is called in the language of this Mac"


@on_a_mac
def test_nothing_of_macos_is_loaded_before_somebody_asks() -> None:
    code = "import sys, cortex.libs.utils.this_mac as m; m.ThisMac(); print('Quartz' in sys.modules)"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert ran.stdout.strip() == "False", ran.stderr


def test_on_another_system_nobody_is_there_and_nothing_is_against_anything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert answers(ThisMac()) == NO_ANSWER
    assert ThisMac().about(FINDER) == ("", "neither")


def test_a_mac_that_has_no_answer_is_no_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    for name in ("Quartz", "AppKit", "CoreAudio", "objc"):
        monkeypatch.setitem(sys.modules, name, None)
    assert answers(ThisMac()) == NO_ANSWER
    assert ThisMac().about(FINDER) == ("", "neither")


# -- hands ------------------------------------------------------------------


def test_only_the_hardware_counts(quartz: SimpleNamespace) -> None:
    """What a program types for itself is nobody."""

    assert ThisMac().since_input() == 0.5
    assert quartz.asked == [(quartz.kCGEventSourceStateHIDSystemState, quartz.kCGAnyInputEventType)]


@pytest.mark.parametrize("kind", [10, 1, 3, 25, 22])
def test_hands_are_keys_buttons_and_the_wheel(quartz: SimpleNamespace, kind: int) -> None:
    quartz.since[kind] = 2.0
    assert ThisMac().since_hands() == 2.0


def test_nobody_can_be_there_behind_a_locked_or_dark_screen(quartz: SimpleNamespace) -> None:
    assert ThisMac().in_use()
    for session in (None, {"kCGSSessionOnConsoleKey": False}, {"CGSSessionScreenIsLocked": True}):
        quartz.session = session
        assert not ThisMac().in_use()
    quartz.session, quartz.asleep = {}, True
    assert not ThisMac().in_use()


# -- what is on the screen --------------------------------------------------


@pytest.mark.parametrize("turned", [True, False], ids=["main thread", "another thread"])
def test_news_of_the_program_in_front_is_let_in_first(
    monkeypatch: pytest.MonkeyPatch, turned: bool
) -> None:
    """Where the window of the app turns the run loop, nobody else may."""

    turns: list[float] = []
    program = SimpleNamespace(bundleIdentifier=lambda: "com.apple.Terminal")
    space = SimpleNamespace(frontmostApplication=lambda: program if turns or not turned else None)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(
        sys.modules, "AppKit",
        SimpleNamespace(NSWorkspace=SimpleNamespace(sharedWorkspace=lambda: space)),
    )
    monkeypatch.setitem(
        sys.modules, "CoreFoundation",
        SimpleNamespace(
            CFRunLoopRunInMode=lambda mode, seconds, once: turns.append(seconds),
            kCFRunLoopDefaultMode="default",
        ),
    )
    said: list[str] = []
    if turned:
        said.append(ThisMac().in_front())
    else:
        thread = threading.Thread(target=lambda: said.append(ThisMac().in_front()))
        thread.start()
        thread.join(5)
    assert (said, turns) == (["com.apple.Terminal"], [0] if turned else [])


@pytest.mark.parametrize(
    ("mirrored", "taken", "seen"),
    [(set(), set(), False), ({2}, set(), True), (set(), {1}, True), ({1, 2}, {1, 2}, True)],
)
def test_a_display_that_is_mirrored_or_taken_over_is_seen_by_others(
    quartz: SimpleNamespace, mirrored: set[int], taken: set[int], seen: bool
) -> None:
    quartz.displays[2] = quartz.displays[1]
    quartz.mirrored, quartz.taken = mirrored, taken
    assert ThisMac().others_see_it() is seen
    quartz.CGGetActiveDisplayList = lambda most, *_: (1000, None, None)
    assert ThisMac().others_see_it() is False


def window(x: float, y: float, width: float, height: float, layer: int = 0) -> dict[str, Any]:
    return {"layer": layer, "bounds": {"X": x, "Y": y, "Width": width, "Height": height}}


@pytest.mark.parametrize(
    ("windows", "covered"),
    [
        ([], False),
        ([window(0, 0, 1512, 982)], True),
        ([window(0, 0, 1511, 980)], True),
        ([window(0, 38, 1512, 944)], False),  # below the menu bar
        ([window(0, 0, 1512, 24, layer=25), window(0, 0, 1512, 982)], True),
        ([window(100, 100, 600, 400), window(0, 0, 1512, 982)], False),  # behind another one
        ([window(1512, -98, 1920, 1080)], True),  # on the second display
        ([window(0, 0, 1920, 1080)], False),
    ],
)
def test_a_window_that_fills_a_display_covers_it(
    quartz: SimpleNamespace, windows: list[dict[str, Any]], covered: bool
) -> None:
    quartz.displays[2] = SimpleNamespace(
        origin=SimpleNamespace(x=1512, y=-98), size=SimpleNamespace(width=1920, height=1080)
    )
    quartz.windows = windows
    assert ThisMac().is_covered() is covered


# -- what plays -------------------------------------------------------------

WEBKIT = (
    "/System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.GPU.xpc"
    "/Contents/MacOS/com.apple.WebKit.GPU"
)
"""Where a process lies that shows films for Safari."""

@on_a_mac
@pytest.mark.parametrize(("number", "home", "name", "runs", "plays"), [
    ("its own", None, "", "", True), ("another", "/usr/bin", "", "", True),
    ("another", "/System/Applications/Utilities/Terminal.app", "", "", False),
    ("another", None, None, "", False), ("ours", "/usr/bin", "", "", False),
    ("another", "/Applications/Safari.app", "com.apple.Safari", WEBKIT, True),
    ("another", "/Applications/Safari.app", "com.apple.Safari", "", False),
    ("another", "/System/Applications/Mail.app", "com.apple.mail", WEBKIT, False),
], ids=["itself", "a helper inside of it", "something else", "without a home", "Cortex",
        "Safari, by a process of WebKit", "something else beside Safari", "Safari beside something else"])
def test_only_the_program_in_front_plays_and_nothing_that_keeps_the_mac_awake(
    monkeypatch: pytest.MonkeyPatch, number: str, home: str | None, name: str | None, runs: str, plays: bool
) -> None:
    """``caffeinate -d`` really runs. Which program is in front is made up."""

    if runs:
        monkeypatch.setattr(this_mac, "_runs", lambda process: runs)
    awake = subprocess.Popen(["/usr/bin/caffeinate", "-d", "-t", "30"])
    try:
        while awake.pid not in this_mac._who_keeps_the_display_awake():
            assert awake.poll() is None
        numbers = {"its own": awake.pid, "another": 1, "ours": os.getpid()}
        place = None if home is None else SimpleNamespace(path=lambda: home)
        program = SimpleNamespace(
            processIdentifier=lambda: numbers[number], bundleURL=lambda: place, bundleIdentifier=lambda: name
        )
        monkeypatch.setattr(this_mac, "_the_one_in_front", lambda: program)
        assert ThisMac().something_plays() and ThisMac().front_plays() is plays
    finally:
        awake.kill()
        awake.wait()
