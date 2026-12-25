"""One owner, four verbs, one at a time, and the light is off when they are through."""

from __future__ import annotations

import asyncio
import ctypes
import gc
import logging
import os
import random
import sys
import threading
import time
import weakref
from collections.abc import Callable, Coroutine
from typing import Any

import numpy as np
import pytest

from cortex.services.camera import (
    Camera,
    Followed,
    Moment,
    Nothing,
    Reading,
    Refused,
    Value,
    frames,
    verbs,
)
from cortex.services.camera import camera as camera_module
from cortex.services.camera import use as use_module
from cortex.services.camera.session import Patience
from cortex.tests.unit.camera.double import (
    IDENTIFIER,
    PACE,
    FakeFacts,
    FakeHardware,
    Life,
    Person,
    Scene,
    SkinFinder,
    somebody,
)
from cortex.tests.unit.camera.signals import alive as made_alive

PATIENT = Patience(first=3.0, next=3.0, look=0.02)
"""Pictures come late if the Mac has much to do. That must not look as if none came any more."""
QUICK = Patience(first=0.4, next=0.4, look=0.02)
"""For whoever waits until none comes."""


def camera(
    *scenes: Scene, facts: FakeFacts | None = None, patience: Patience = PATIENT, **more: Any
) -> tuple[Camera, FakeHardware]:
    hardware = FakeHardware(*scenes, **more)
    return Camera(facts or FakeFacts(), Life(), hardware=hardware, patience=patience), hardware


async def answer(what: Coroutine[Any, Any, Any]) -> Any:
    """The answer, or the reason why there is none. Nothing here may take long."""

    try:
        return await asyncio.wait_for(what, 20)
    except Refused as refused:
        return refused.why


# -- each verb by itself ------------------------------------------------------


async def test_there_somebody_is_there() -> None:
    owner_, mac = camera()
    assert await owner_.there() == "there"
    assert not mac.light and mac.ledger.opened == mac.ledger.released == 1


async def test_there_nobody_is_there() -> None:
    empty, mac = camera(picture=somebody(Person(here=lambda t: False)))
    assert await empty.there() == "away"
    assert mac.ledger.released == 1
    poster, _ = camera(picture=somebody(Person(width=40.0)))
    assert await poster.there() == "away"


async def test_there_it_waits_for_the_light_and_then_cannot_tell() -> None:
    """The first pictures of a camera are dark. From them nobody can say that it is empty."""

    late = somebody(Person(light=lambda t: 0.05 if t < 1.0 else 1.0), seconds=4)
    waking, _ = camera(picture=late)
    assert await waking.there() == "there"
    night = somebody(Person(here=lambda t: False, light=lambda t: 0.05))
    dark, mac = camera(Scene(speed=6.0), picture=night)
    began = time.monotonic()
    assert await dark.there() == "cannot tell"
    assert time.monotonic() - began < 3.0
    await asyncio.sleep(0.05)
    assert not mac.light


@pytest.mark.to_the_moment
@pytest.mark.parametrize("what", ["loading", "the camera", "finding", "the release"])
async def test_there_is_an_answer_in_time_however_long_the_work_stands_still(
    what: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a Mac that is busy, any step of it can take longer than anybody wants to wait."""

    monkeypatch.setattr(camera_module, "PEEK", 0.3)

    class Slow(SkinFinder):
        def __init__(self) -> None:
            super().__init__()
            time.sleep(1.0 if what == "loading" else 0.0)

        def find(self, luma: np.ndarray, chroma: np.ndarray) -> Any:
            time.sleep(1.0 if what == "finding" else 0.0)
            return super().find(luma, chroma)

    scene = {"the camera": Scene(begins_after=1.0), "the release": Scene(ends_after=1.0)}
    owner_, mac = camera(scene.get(what, Scene(speed=1.0)), Scene(), finder=Slow)
    began = time.monotonic()
    said = await owner_.there()
    assert time.monotonic() - began < 0.4
    # What was found out in time is said, also if macOS takes long to switch the light off.
    assert said == ("there" if what == "the release" else "cannot tell")
    await asyncio.sleep(1.2)
    assert not mac.light and mac.ledger.opened == mac.ledger.released
    assert mac.ledger.opened == (0 if what == "loading" else 1)  # not for nobody


@pytest.fixture(scope="module")
def alive() -> Callable[[float, int], tuple[np.ndarray, np.ndarray]]:
    """Somebody with a pulse of 66 who breathes twelve times a minute."""

    return made_alive(breath=5.0)


async def test_a_look_gives_two_numbers_and_then_the_light_is_off(alive: Any) -> None:
    owner_, mac = camera(picture=alive, finder=lambda: SkinFinder(tremble=0.3))
    said = await owner_.look(60)
    assert isinstance(said, Reading)
    assert isinstance(said.rate, Value) and isinstance(said.breathing, Value)
    assert said.rate.value == pytest.approx(66, abs=2)
    assert said.breathing.value == pytest.approx(12, abs=0.7)
    assert not mac.light
    assert not said.witnessed


async def test_a_look_is_borne_out_by_an_earlier_one_that_said_about_the_same(alive: Any) -> None:
    async def look(earlier: list[float]) -> Reading:
        owner_, _ = camera(picture=alive, finder=lambda: SkinFinder(tremble=0.3))
        return await owner_.look(42, earlier)

    near, far = await look([120.0, 78.0]), await look([90.0, 45.0])
    assert isinstance(near.rate, Value) and near.witnessed
    assert isinstance(far.rate, Value) and not far.witnessed
    nobody, _ = camera(picture=somebody(Person(here=lambda t: False)))
    assert not (await nobody.look(42, [66.0])).witnessed


async def test_a_look_without_a_face_is_not_worth_a_minute() -> None:
    owner_, mac = camera(picture=somebody(Person(here=lambda t: False)))
    said = await owner_.look()
    assert said == Reading(Nothing("no face"), Nothing("no face"))
    delivered = mac.devices[0]
    assert not delivered.light


async def test_following_tells_the_breath_and_the_pulse_and_at_the_end_both(alive: Any) -> None:
    began = Life().continuous_ns() / 1e9
    owner_, mac = camera(
        Scene(frames=int(120 * PACE), then="lid"), picture=alive,
        finder=lambda: SkinFinder(tremble=0.3),
    )
    told: list[Moment] = []
    said = await owner_.follow(told.append)
    assert isinstance(said, Followed)
    assert said.ended == "The lid was closed."
    points = [point for moment in told for point in moment.points]
    ats = [point.at for point in points]
    assert ats == sorted(ats) and len(set(ats)) == len(ats)
    # They are on the clock that counts the sleep, and not on that of the camera.
    assert 0 <= ats[0] - began - 2.0 < 5 and ats[-1] - ats[0] == pytest.approx(117, abs=1.5)
    shown = np.array([(p.at - ats[0], p.height) for p in points if p.height is not None])
    assert len(shown) > 0.8 * (120 - 2 - 5) * 15
    true = np.sin(2 * np.pi * 0.2 * (shown[:, 0] + 2.0))
    assert np.corrcoef(shown[:, 1], true)[0, 1] > 0.97
    pulses = [(moment.points[-1].at - ats[0], moment.pulse) for moment in told if moment.pulse]
    assert pulses and pulses[-1][1].value == pytest.approx(66, abs=2)
    assert pulses[0][0] > 79  # forty seconds, and forty others that bear them out
    assert isinstance(said.before, Value) and isinstance(said.after, Value)
    assert said.before.value == pytest.approx(66, abs=2) == said.after.value
    assert not mac.light


async def test_whoever_stops_breathing_along_gets_what_there_is() -> None:
    owner_, _ = camera(Scene(speed=1.0))
    told: list[Moment] = []
    following = asyncio.create_task(owner_.follow(told.append))
    await asyncio.sleep(0.3)
    assert await owner_.stop()
    said = await following
    assert said == Followed(Nothing("not sure"), Nothing("not sure"), ended="")


# -- one at a time ------------------------------------------------------------


@pytest.mark.to_the_moment
async def test_a_second_wish_waits_for_nobody() -> None:
    owner_, mac = camera(Scene(speed=1.0))
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.05)
    began = time.monotonic()
    assert await answer(owner_.look()) == "Cortex is already looking for a minute."
    assert await answer(owner_.there()) == "Cortex is already looking for a minute."
    assert await answer(owner_.follow(lambda _: None)) == "Cortex is already looking for a minute."
    assert time.monotonic() - began < 0.2
    assert not looking.done()  # and it disturbs nobody
    await owner_.stop()
    assert await looking == "It was stopped."
    assert mac.ledger.opened == 1


async def test_breathing_along_ends_a_glance_and_nothing_else() -> None:
    dark = Scene(speed=1.0)
    owner_, mac = camera(dark, picture=somebody(Person(here=lambda t: False)))
    glance = asyncio.create_task(answer(owner_.there()))
    await asyncio.sleep(0.05)
    following = asyncio.create_task(answer(owner_.follow(lambda _: None)))
    assert await glance == "cannot tell"
    await asyncio.sleep(0.2)
    assert mac.light and mac.ledger.opened == 2 and mac.ledger.most == 1
    busy = "The breathing screen is using the camera."
    assert await answer(owner_.there()) == busy
    assert await answer(owner_.follow(lambda _: None)) == busy
    await owner_.stop()
    await following
    assert mac.ledger.released == 2


async def test_who_watches_gives_way_to_whatever_the_person_asks_for() -> None:
    owner_, mac = camera(Scene(speed=1.0))
    for wish in (lambda: owner_.look(), lambda: owner_.follow(lambda _: None)):
        watching = asyncio.create_task(answer(owner_.watch(lambda _: None)))
        await asyncio.sleep(0.1)
        assert await answer(owner_.there()) == "Cortex is watching while you work."
        assert await answer(owner_.watch(lambda _: None)) == "Cortex is watching while you work."
        asked = asyncio.create_task(answer(wish()))
        assert await watching == ""  # they have wanted it themselves, so there is nothing to say
        await asyncio.sleep(0.2)
        assert mac.light and mac.ledger.most == 1 and not asked.done()
        await owner_.stop()
        await asked
    assert mac.ledger.opened == mac.ledger.released == 4


async def test_whoever_has_seen_enough_ends_it_without_a_reason() -> None:
    owner_, mac = camera(Scene(speed=1.0))
    watching = asyncio.create_task(owner_.watch(lambda _: None))
    await asyncio.sleep(0.2)
    assert mac.light
    assert await owner_.stop()
    assert await watching == "" and not mac.light


async def test_right_after_one_the_next_can_begin() -> None:
    """macOS goes on saying for a moment that a camera is in use. It was Cortex."""

    facts = FakeFacts()
    owner_, mac = camera(facts=facts)
    assert await owner_.there() == "there"
    facts.used = True
    assert await owner_.there() == "there"
    assert mac.ledger.most == 1


# -- when it may not ----------------------------------------------------------


@pytest.mark.parametrize(
    ("fact", "why"),
    [
        ("is_paused", "Cortex is paused."),
        ("is_locked", "The screen is locked."),
        ("is_closed", "The lid is closed."),
        ("calling", "You are on a call."),
        ("used", "Another program is using the camera."),
        ("warm", "This Mac is too warm."),
    ],
)
async def test_the_light_does_not_come_on_when_it_must_not(fact: str, why: str) -> None:
    owner_, mac = camera(facts=FakeFacts(**{fact: True}))
    for wish in (owner_.there(), owner_.look(), owner_.follow(lambda _: None)):
        assert await answer(wish) == why
    assert mac.ledger.opened == 0
    assert mac.made == 0  # and nothing was loaded for it


async def test_a_mac_that_has_slept_does_not_wake_up_with_the_light_on() -> None:
    """The time of a use is counted on a clock that goes on while the lid is closed."""

    clock, mac = Life(), FakeHardware(Scene(speed=1.0))
    owner_ = Camera(FakeFacts(), clock, hardware=mac, patience=PATIENT)
    breathing = asyncio.create_task(answer(owner_.follow(lambda _: None)))
    await asyncio.sleep(0.15)
    assert mac.light
    clock.sleep(8 * 3600 * 1000)
    assert isinstance(await asyncio.wait_for(breathing, 2), Followed)
    assert not mac.light


@pytest.mark.parametrize("fact", ["is_paused", "is_locked", "is_closed", "calling", "warm"])
async def test_what_begins_in_the_middle_ends_it(
    fact: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(use_module, "ASK", 0.05)
    facts = FakeFacts()
    owner_, mac = camera(Scene(speed=1.0), facts=facts)
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.15)
    assert mac.light
    setattr(facts, fact, True)
    began = time.monotonic()
    assert isinstance(await looking, str)
    assert time.monotonic() - began < 1.0
    assert not mac.light


async def test_in_use_is_not_asked_while_cortex_has_it() -> None:
    facts = FakeFacts()
    owner_, mac = camera(facts=facts)
    looking = asyncio.create_task(owner_.look(5))
    await asyncio.sleep(0.01)
    facts.used, facts.said = True, "refused"
    assert isinstance(await looking, Reading)


async def test_facts_that_cannot_be_told_speak_against_it() -> None:
    class Broken(FakeFacts):
        def on_a_call(self) -> bool:
            raise OSError

    owner_, mac = camera(facts=Broken())
    assert await answer(owner_.look()) == "Cortex can’t tell whether it may use the camera."
    assert mac.ledger.opened == 0


# -- what can go wrong ----------------------------------------------------------


@pytest.mark.parametrize(
    ("scene", "why"),
    [
        (Scene(refuses="none"), "This Mac has no camera of its own."),
        (Scene(refuses="refused"), "macOS doesn’t let Cortex use the camera."),
        (Scene(refuses="phone"), "Cortex doesn’t use the camera of a phone."),
        (Scene(frames=70, then="lid"), "The lid was closed."),
        (Scene(frames=70, then="taken"), "Another program has taken the camera."),
        (Scene(frames=70, then="gone"), "The camera was unplugged."),
        (Scene(frames=70, then="stopped"), "macOS has stopped the camera."),
        (Scene(frames=0), "The camera sends no picture."),
        (Scene(frames=70), "The camera sends no picture."),
        (Scene(frames=70, then="error"), "The camera could not be used."),
        (Scene(frames=0, then="error"), "The camera could not be used."),
    ],
)
async def test_whatever_becomes_of_the_camera_there_is_a_sentence_and_no_light(
    scene: Scene, why: str
) -> None:
    owner_, mac = camera(scene, patience=QUICK if "no picture" in why else PATIENT)
    assert await answer(owner_.look()) == why
    assert not mac.light and mac.ledger.opened == mac.ledger.released
    assert await answer(owner_.look()) == why  # and it can be asked again


async def test_a_fault_in_the_work_closes_the_camera_and_names_nobody(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Faulty(SkinFinder):
        def points(self, *_: object) -> None:  # type: ignore[override]
            raise ValueError(f"face at 12, 40 of {IDENTIFIER}")

    caplog.set_level(logging.DEBUG)
    owner_, mac = camera(finder=Faulty)
    assert await answer(owner_.look()) == "The camera could not be used."
    assert not mac.light
    assert "ValueError" in caplog.text
    assert "face at" not in caplog.text and IDENTIFIER not in caplog.text


async def test_work_that_falls_behind_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    class Slow(SkinFinder):
        def find(self, *planes: Any) -> Any:
            time.sleep(0.3)
            return super().find(*planes)

    owner_, mac = camera(Scene(speed=30.0), finder=Slow)
    assert await answer(owner_.look()) == "This Mac is too busy."
    assert not mac.light


@pytest.mark.to_the_moment
async def test_work_that_hangs_does_not_keep_anybody_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(camera_module, "MORE", 0.1)
    monkeypatch.setattr(camera_module, "ANYTHING", 0.2)

    class Hangs(SkinFinder):
        def find(self, *planes: Any) -> Any:
            time.sleep(1.0)
            return []

    for wish in ("look", "follow"):
        owner_, mac = camera(Scene(speed=30.0), finder=Hangs)
        began = time.monotonic()
        said = await answer(owner_.look(0.1) if wish == "look" else owner_.follow(print, 0.1))
        assert time.monotonic() - began < 0.6
        nothing = Nothing("not sure")
        busy = "This Mac is too busy."
        assert said == (busy if wish == "look" else Followed(nothing, nothing, ended=busy))
        await asyncio.sleep(0.05)
        assert not mac.light


async def test_who_does_not_wait_any_more_leaves_no_light_on() -> None:
    """A client that dies without a word ends what it has asked for."""

    owner_, mac = camera(Scene(speed=1.0))
    for wish in (owner_.look(), owner_.follow(lambda _: None)):
        task = asyncio.create_task(wish)
        await asyncio.sleep(0.15)
        assert mac.light
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.1)
        assert not mac.light


async def test_who_goes_before_the_light_is_on_does_not_switch_it_on() -> None:
    owner_, mac = camera(finder=lambda: (time.sleep(0.15), SkinFinder())[1])
    task = asyncio.create_task(owner_.look())
    await asyncio.sleep(0.03)
    task.cancel()
    await asyncio.sleep(0.3)
    assert mac.ledger.opened == 0


async def test_who_was_stopped_early_does_not_close_the_camera_of_the_next() -> None:
    """The work of a turn may get going only when it is over, and another one is under way."""

    class Hesitating(FakeFacts):
        first = True

        def paused(self) -> bool:
            if self.first:
                self.first = False
                hesitates.set()
                assert goes_on.wait(5)
            return False

    hesitates, goes_on = threading.Event(), threading.Event()
    owner_, mac = camera(Scene(speed=4.0), facts=Hesitating())
    early = asyncio.create_task(answer(owner_.look()))
    await asyncio.to_thread(hesitates.wait, 5)
    await owner_.stop()
    assert await early == "It was stopped."
    next_ = asyncio.create_task(answer(owner_.look(3)))
    await asyncio.sleep(0.1)
    assert mac.light
    goes_on.set()
    assert isinstance(await next_, Reading)
    assert mac.ledger.opened == mac.ledger.released == 1


async def test_a_listener_that_fails_ends_the_breathing() -> None:
    def gone(_: Moment) -> None:
        raise ConnectionError

    owner_, mac = camera(Scene(speed=1.0))
    said = await answer(owner_.follow(gone))
    assert said == Followed(Nothing("not sure"), Nothing("not sure"))
    await asyncio.sleep(0.1)
    assert not mac.light


async def test_without_a_thread_it_says_so_and_can_be_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """macOS may have none to give for a moment."""

    start, none_left = threading.Thread.start, set[str]()

    def refuse(self: threading.Thread) -> None:
        if self.name in none_left:
            none_left.clear()
            raise RuntimeError("can't start new thread")
        start(self)

    monkeypatch.setattr(threading.Thread, "start", refuse)
    for name in ("look", "camera"):
        none_left.add(name)
        owner_, mac = camera(Scene())
        said = await answer(owner_.look(3))
        assert said == {
            "look": "This Mac is too busy.", "camera": "The camera could not be used."
        }[name]
        assert mac.ledger.opened == 0
        assert isinstance(await answer(owner_.look(3)), Reading)
        assert mac.ledger.opened == mac.ledger.released == 1


async def test_who_loses_patience_with_the_release_calls_nothing_off() -> None:
    owner_, mac = camera(Scene(speed=1.0, ends_after=0.4), Scene())
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.1)
    released = owner_.end()
    assert released is not None
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(asyncio.wrap_future(released), 0.05)
    assert await looking == "It was stopped."
    assert isinstance(await answer(owner_.look(3)), Reading)
    assert await owner_.stop() and mac.ledger.most == 1


# -- what is left ----------------------------------------------------------------


@pytest.mark.parametrize("verb", ["there", "look", "follow"])
@pytest.mark.parametrize(
    "end",
    ["well", "lid", "gone", "taken", "stopped", "silence", "error", "a pause", "a call", "stop",
     "nobody waits", "a fault"],
)
async def test_of_a_face_nothing_is_left_however_it_has_ended(
    end: str, verb: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No picture, no colours and no points, and not what has found the face either: Vision
    keeps the last picture that it was shown."""

    seen: list[weakref.ref[Any]] = []
    cut, traces = frames.cut, verbs.Traces

    def cut_and_noted(frame: frames.Frame, window: frames.Window | None) -> frames.Cut:
        kept = cut(frame, window)
        seen.append(weakref.ref(kept.luma))
        return kept

    def made_and_noted(*args: Any, **more: Any) -> Any:
        made = traces(*args, **more)
        seen.append(weakref.ref(made))
        return made

    class Finder(SkinFinder):
        def __init__(self) -> None:
            super().__init__()
            seen.append(weakref.ref(self))

        def find(self, *planes: Any) -> Any:
            if verb == "there" and end != "well":
                return []  # it goes on until something ends it
            return super().find(*planes)

        def points(self, *planes: Any) -> Any:
            if end == "a fault" and self.asked > 20:
                raise ValueError
            return super().points(*planes)

    monkeypatch.setattr(frames, "cut", cut_and_noted)
    monkeypatch.setattr(verbs, "Traces", made_and_noted)
    monkeypatch.setattr(verbs, "EMPTY", 10_000)
    monkeypatch.setattr(use_module, "ASK", 0.02)
    facts = FakeFacts()
    by_itself = end in {"lid", "gone", "taken", "stopped", "silence", "error"}
    scene = Scene(frames=70, then=end) if by_itself else Scene(speed=20.0)  # type: ignore[arg-type]
    owner_, mac = camera(scene, facts=facts, finder=Finder)
    wish: dict[str, Callable[[], Any]] = {
        "there": owner_.there, "look": lambda: owner_.look(3 if end == "well" else 60),
        "follow": lambda: owner_.follow(lambda _: None, 0.5 if end == "well" else 60),
    }
    asked = asyncio.create_task(answer(wish[verb]()))
    if not by_itself and end not in {"well", "a fault"}:
        await asyncio.sleep(0.25)
        facts.is_paused, facts.calling = end == "a pause", end == "a call"
        if end == "stop":
            await owner_.stop()
        if end == "nobody waits":
            asked.cancel()
    await asyncio.wait({asked})
    del asked
    for _ in range(100):
        gc.collect()
        if all(one() is None for one in seen):
            break
        await asyncio.sleep(0.02)
    assert len(seen) >= 2 and [one() for one in seen] == [None] * len(seen)
    assert not mac.light


async def test_nobody_but_who_has_asked_keeps_what_was_found() -> None:
    """If they forget it, it is forgotten."""

    def readings() -> int:
        gc.collect()
        return sum(type(each) is Reading for each in gc.get_objects())

    before = readings()
    owner_, _ = camera()
    said = await owner_.look(3)
    assert readings() == before + 1
    del said
    for _ in range(100):  # its thread is about to end
        if readings() == before:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the camera still knows it")


# -- stop ----------------------------------------------------------------------


@pytest.mark.to_the_moment
async def test_stop_comes_back_within_half_a_second_also_if_macos_does_not() -> None:
    owner_, mac = camera(Scene(speed=1.0, ends_after=1.2), Scene())
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.05)
    began = time.monotonic()
    assert not await owner_.stop()
    assert time.monotonic() - began < 0.5
    assert await looking == "It was stopped."
    assert mac.light  # macOS still has it, and nobody else opens it meanwhile
    assert await owner_.there() == "there"
    assert mac.ledger.most == 1
    assert await owner_.stop()
    assert not mac.light


async def test_stop_while_it_is_still_opening() -> None:
    owner_, mac = camera(Scene(begins_after=0.25))
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.05)
    assert mac.light
    assert await owner_.stop()
    assert await looking == "It was stopped."
    assert not mac.light


async def test_stop_with_nothing_to_stop() -> None:
    owner_, _ = camera()
    assert await owner_.stop()
    await owner_.there()
    assert await owner_.stop() and await owner_.stop()


async def test_the_end_can_be_called_from_any_thread() -> None:
    owner_, mac = camera(Scene(speed=1.0))
    looking = asyncio.create_task(answer(owner_.look()))
    await asyncio.sleep(0.05)
    thread = threading.Thread(target=owner_.end)
    thread.start()
    assert await looking == "It was stopped."
    thread.join()
    released = owner_.end()
    assert released is not None
    released.result(1.0)
    assert not mac.light


# -- the rest --------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS has these classes")
async def test_the_work_is_as_urgent_as_the_rest_of_the_program() -> None:
    """If it were less so, it would stand still on a busy Mac with Python's lock in its hand,
    and the daemon with it."""

    classes: list[int] = []

    class Asks(SkinFinder):
        def find(self, luma: np.ndarray, chroma: np.ndarray) -> Any:
            classes.append(ctypes.CDLL(None).qos_class_self())
            return super().find(luma, chroma)

    owner_, _ = camera(Scene(frames=70, then="lid"), finder=Asks)
    for wish in (owner_.there(), owner_.look(), owner_.follow(lambda _: None)):
        await answer(wish)
    usual = await asyncio.to_thread(ctypes.CDLL(None).qos_class_self)
    assert len(classes) >= 3 and set(classes) == {usual}


async def test_the_camera_that_was_chosen_is_asked_for() -> None:
    mac = FakeHardware()
    chosen: list[str | None] = [None, "a-camera-on-the-desk"]
    owner_ = Camera(
        FakeFacts(), Life(), chosen=lambda: chosen.pop(0), hardware=mac, patience=PATIENT
    )
    await owner_.there()
    await owner_.there()
    assert mac.chosen == [None, "a-camera-on-the-desk"]


async def test_low_power_spares_the_battery_only_where_nobody_has_asked() -> None:
    owner_, _ = camera(facts=FakeFacts(saving=True, left=0.2))
    assert await answer(owner_.there()) == "The battery is low."
    assert isinstance(await answer(owner_.look(3)), Reading)


ROUNDS = int(os.environ.get("CORTEX_CAMERA_ROUNDS", "400"))


def scene(rng: random.Random) -> Scene:
    """Anything that can happen to a camera, in a short life."""

    return Scene(
        refuses=rng.choice([None] * 9 + ["none", "refused", "taken"]),  # type: ignore[arg-type]
        begins_after=rng.choice([0.0, 0.0, 0.001, 0.004]),
        ends_after=rng.choice([0.0, 0.0, 0.001, 0.004]),
        frames=rng.choice([0, 1, 20, 70, 130, 400]),
        then=rng.choice(["silence", "error", "lid", "gone", "taken", "stopped"]),
        speed=rng.choice([0.0, 0.0, 300.0]),
        late=rng.choice([0, 0, 5]),
    )


@pytest.mark.parametrize("part", range(4))
async def test_whatever_happens_in_whatever_order_the_light_goes_out(part: int) -> None:
    """The three verbs, a stop, a pause, a client that goes, and errors, at random moments."""

    rng = random.Random(part)
    show = somebody(seconds=1.0)
    patience = Patience(first=0.03, next=0.02, look=0.002)
    refused = answered = stopped = 0
    for number in range(ROUNDS // 4):
        facts = FakeFacts()
        mac = FakeHardware(*(scene(rng) for _ in range(6)), picture=show)
        owner_ = Camera(facts, Life(), hardware=mac, patience=patience)
        tasks: list[asyncio.Task[Any]] = []
        for _ in range(rng.randint(2, 7)):
            what = rng.random()
            if what < 0.2:
                tasks.append(asyncio.create_task(answer(owner_.there())))
            elif what < 0.45:
                tasks.append(asyncio.create_task(answer(owner_.look(rng.choice([1.0, 45.0])))))
            elif what < 0.65:
                tasks.append(asyncio.create_task(answer(owner_.follow(lambda _: None, 30.0))))
            elif what < 0.8:
                began = time.monotonic()
                assert await owner_.stop() in (True, False)
                assert time.monotonic() - began < 1.0
                stopped += 1
            elif what < 0.9:
                facts.is_paused = not facts.is_paused
            elif tasks:
                rng.choice(tasks).cancel()
            await asyncio.sleep(rng.choice([0.0, 0.0, 0.0005, 0.002, 0.006]))
        assert await owner_.stop(), (part, number)
        for said in await asyncio.gather(*tasks, return_exceptions=True):
            assert not isinstance(said, Exception), (part, number, said)
            refused += isinstance(said, str)
            answered += isinstance(said, Reading | Followed)
        assert not mac.light, (part, number)
        assert mac.ledger.opened == mac.ledger.released, (part, number)
        assert mac.ledger.most <= 1, (part, number)
    # The rounds are worth something only if all of it has happened.
    assert refused > ROUNDS // 20 and answered > ROUNDS // 40 and stopped > ROUNDS // 16


async def test_no_thread_is_left_when_all_is_over() -> None:
    owner_, _ = camera()
    await owner_.there()
    await answer(owner_.look(3))
    await owner_.stop()
    for _ in range(100):
        names = [thread.name for thread in threading.enumerate()]
        if not {"camera", "there", "look", "follow"} & set(names):
            return
        await asyncio.sleep(0.01)
    raise AssertionError(names)
