"""What macOS says about this Mac, and what Cortex makes of it."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from cortex.services.camera import mac
from cortex.services.camera.allowed import Permission, why_not
from cortex.services.camera.mac import ThisMac


def this_mac(*, paused: bool = False, on_a_call: bool = False) -> ThisMac:
    return ThisMac(lambda: paused, lambda: on_a_call)


def test_whether_it_is_paused_and_whether_somebody_calls_the_daemon_knows() -> None:
    assert not this_mac().paused() and not this_mac().on_a_call()
    assert this_mac(paused=True).paused() and this_mac(on_a_call=True).on_a_call()


@pytest.mark.parametrize(
    ("session", "asleep", "locked"),
    [
        ({"kCGSSessionOnConsoleKey": True}, False, False),
        ({"kCGSSessionOnConsoleKey": True, "CGSSessionScreenIsLocked": 1}, False, True),
        ({"kCGSSessionOnConsoleKey": False}, False, True),  # somebody else is logged in
        ({"kCGSSessionOnConsoleKey": True}, True, True),
        (None, False, True),
    ],
)
def test_when_the_screen_counts_as_locked(
    monkeypatch: pytest.MonkeyPatch, session: dict[str, Any] | None, asleep: bool, locked: bool
) -> None:
    screen = SimpleNamespace(
        CGSessionCopyCurrentDictionary=lambda: session,
        CGMainDisplayID=lambda: 1,
        CGDisplayIsAsleep=lambda _: asleep,
    )
    monkeypatch.setitem(sys.modules, "Quartz", screen)
    assert this_mac().locked() is locked


@pytest.mark.parametrize(("said", "closed"), [(True, True), (False, False), (None, False)])
def test_a_mac_without_a_lid_has_it_open(
    monkeypatch: pytest.MonkeyPatch, said: bool | None, closed: bool
) -> None:
    monkeypatch.setattr(mac, "_of_the_mac", {"AppleClamshellState": said}.get)
    assert this_mac().lid_closed() is closed


def power(state: str, now: int, whole: int = 100) -> dict[str, Any]:
    return {
        "Type": "InternalBattery", "Power Source State": state,
        "Current Capacity": now, "Max Capacity": whole,
    }


@pytest.mark.parametrize(
    ("sources", "left"),
    [
        ([], None),
        ([{"Type": "UPS", "Power Source State": "Battery Power"}], None),
        ([power("AC Power", 40)], None),
        ([power("Battery Power", 40)], 0.4),
        ([{"Type": "UPS"}, power("Battery Power", 2500, 5000)], 0.5),
    ],
)
def test_the_battery_counts_only_while_it_is_needed(
    monkeypatch: pytest.MonkeyPatch, sources: list[dict[str, Any]], left: float | None
) -> None:
    monkeypatch.setattr(mac, "_power_sources", lambda: sources)
    assert this_mac().battery() == left


def test_a_camera_that_runs_anywhere_is_in_use(monkeypatch: pytest.MonkeyPatch) -> None:
    runs: dict[int, list[int]] = {31: [0], 44: [1]}

    def ask_all(whom: int, what: int) -> list[int]:
        return list(runs) if whom == 1 else runs[whom]

    monkeypatch.setattr(mac, "_ask_all", ask_all)
    assert this_mac().in_use()
    runs[44] = [0]
    assert not this_mac().in_use()
    runs[44] = []  # it was unplugged between the two questions
    assert not this_mac().in_use()


@pytest.mark.parametrize(
    ("status", "said"), [(3, "granted"), (0, "not asked"), (1, "refused"), (2, "refused")]
)
def test_what_the_person_has_told_macos(
    monkeypatch: pytest.MonkeyPatch, status: int, said: Permission
) -> None:
    device = SimpleNamespace(authorizationStatusForMediaType_=lambda _: status)
    macos = SimpleNamespace(
        AVCaptureDevice=device, AVMediaTypeVideo="vide",
        AVAuthorizationStatusAuthorized=3, AVAuthorizationStatusNotDetermined=0,
    )
    monkeypatch.setitem(sys.modules, "AVFoundation", macos)
    assert this_mac().permission() == said


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
def test_macos_answers_every_question_and_opens_nothing_for_it() -> None:
    """The names of the services and of the numbers are only right if a real Mac knows them."""

    facts = this_mac()
    for said in (facts.locked(), facts.lid_closed(), facts.in_use(), facts.saving_power(),
                 facts.too_warm()):
        assert isinstance(said, bool)
    left = facts.battery()
    assert left is None or 0 <= left <= 1
    assert facts.permission() in {"granted", "refused", "not asked"}
    assert mac._ask_all(mac._SYSTEM, int.from_bytes(b"nono")) == []
    why = why_not(facts, asked_for=True)
    assert why != "Cortex can’t tell whether it may use the camera."
