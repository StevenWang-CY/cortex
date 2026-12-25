"""What macOS says about this Mac, and what Cortex makes of it."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from cortex.application.clock import SYSTEM_CLOCK
from cortex.libs.utils import listening
from cortex.libs.utils.this_mac import ThisMac
from cortex.services.camera import Refused, mac
from cortex.services.camera.allowed import Permission, why_not
from cortex.services.camera.mac import FactsOfThisMac
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.surroundings import Surroundings
from cortex.services.this_camera import ThisCamera
from cortex.tests.unit.camera.double import FakeHardware


def this_mac(*, paused: bool = False, on_a_call: bool = False) -> FactsOfThisMac:
    return FactsOfThisMac(lambda: paused, lambda: on_a_call)


def test_whether_it_is_paused_the_daemon_knows() -> None:
    assert this_mac(paused=True).paused() and not this_mac().paused()


@pytest.mark.parametrize(
    ("daemon", "listening", "older", "answer"),
    [
        (False, frozenset(), None, False),
        (False, {"us.zoom.xos"}, None, True),
        (False, {"com.electron.wispr-flow.helper"}, None, False),
        (False, None, True, True),
        (False, None, False, False),
        (True, frozenset(), None, True),
        (True, None, None, True),
    ],
)
def test_who_is_on_a_call(
    monkeypatch: pytest.MonkeyPatch, daemon: bool, listening: Any, older: bool | None,
    answer: bool,
) -> None:
    """If the daemon says so, or if a program listens. An older macOS only knows whether the
    microphone runs."""

    monkeypatch.setattr(mac, "listeners", lambda: listening)
    monkeypatch.setattr(mac, "the_usual_microphone_runs", lambda: older)
    assert this_mac(on_a_call=daemon).on_a_call() is answer


@pytest.mark.parametrize("error", [LookupError, OSError])
async def test_if_macos_cannot_say_whether_somebody_calls_the_light_stays_off(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """As the daemon wires it. Its own question says that there is no call if nobody can tell,
    and that is enough to say something, but not to open a camera."""

    def broken(*_: object) -> bytes:
        raise error

    monkeypatch.setattr(listening, "_read", broken)
    monkeypatch.setattr(FactsOfThisMac, "locked", lambda self: False)
    monkeypatch.setattr(FactsOfThisMac, "lid_closed", lambda self: False)
    hardware = FakeHardware()
    mac = ThisMac()
    daemons = Surroundings(mac, SYSTEM_CLOCK, KnownPrograms(mac.about), lambda: None)
    eyes = ThisCamera(SYSTEM_CLOCK, lambda: False, daemons.listens, hardware=hardware)
    assert not daemons.listens()
    with pytest.raises(Refused, match="can’t tell"):
        await eyes.look(lambda: None, ())
    assert not hardware.devices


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
    runs = {31: 0, 44: 1}

    def ask(whom: int, what: int) -> list[int]:
        if whom != 1 and whom not in runs:
            raise LookupError
        return [31, 44] if whom == 1 else [runs[whom]]

    monkeypatch.setattr(mac, "_ask", ask)
    assert this_mac().in_use()
    del runs[44]  # it was unplugged between the two questions
    assert not this_mac().in_use()
    runs[44] = 0
    assert not this_mac().in_use()


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
def test_if_macos_does_not_say_which_cameras_run_one_may(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mac, "_DEVICES", int.from_bytes(b"nono"))
    with pytest.raises(LookupError):
        this_mac().in_use()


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
    for said in (facts.locked(), facts.lid_closed(), facts.on_a_call(), facts.in_use(),
                 facts.saving_power(), facts.too_warm()):
        assert isinstance(said, bool)
    left = facts.battery()
    assert left is None or 0 <= left <= 1
    assert facts.permission() in {"granted", "refused", "not asked"}
    why = why_not(facts, asked_for=True)
    assert why != "Cortex can’t tell whether it may use the camera."
