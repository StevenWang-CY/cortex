"""What only the limits that ship can show. All of it happens at the pace of life, and side by
side, so that it takes no longer than the longest of it.

Whatever stands still, and whoever is gone, the light goes out by itself. Nothing else may run
meanwhile, or it is the pace of the Mac that is measured.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Coroutine
from itertools import pairwise
from typing import Any

import numpy as np
import pytest

from cortex.services.camera import Camera, Followed, Moment, Nothing, Refused
from cortex.tests.unit.camera.double import (
    FakeDevice,
    FakeFacts,
    FakeHardware,
    Life,
    Person,
    Scene,
    SkinFinder,
    somebody,
)

pytestmark = pytest.mark.to_the_moment

GOES_WELL = 3.0
"""Seconds of light, after which something goes wrong."""
SEEN_LATE = 0.5
"""By so many seconds a busy Mac may notice too late that the light is on. Then it seems to have
been on for less than it was."""
NOTHING = Nothing("not sure")


class Use:
    """One use of a made-up camera, and what came of it. The camera tells of each question that
    it is asked, and of each frame that it brings."""

    def __init__(self, scene: Scene, *, person: Person | None = None) -> None:
        self.came: float | None = None
        self.went: float | None = None
        self.said: Any = None
        self.said_at = 0.0
        self.told: list[tuple[float, Moment]] = []
        """What somebody who breathes along was told, and when."""
        self.asked: dict[str, int] = {"facts": 0, "device": 0}
        self.goes_on = threading.Event()
        """Until then what hangs hangs."""
        use = self

        class Finder(SkinFinder):
            def find(self, *planes: Any) -> Any:
                use.work()
                return super().find(*planes)

            def points(self, *planes: Any) -> Any:
                use.work()
                return super().points(*planes)

        class Facts(FakeFacts):
            def paused(self) -> bool:
                use.asked["facts"] += 1
                return use.question()

        class Mac(FakeHardware):
            def device(self, chosen: str | None, now: Callable[[], float]) -> FakeDevice:
                device = super().device(chosen, now)
                trouble = device.trouble

                def counted() -> Any:
                    use.asked["device"] += 1
                    return trouble()

                device.trouble = counted  # type: ignore[method-assign]
                return device

        self.mac = Mac(scene, picture=somebody(person), finder=Finder)
        self.camera = Camera(Facts(), Life(), hardware=self.mac)

    def work(self) -> None:
        """What a test makes of the work on a picture,"""

    def question(self) -> bool:
        """and of a question to macOS."""

        return False

    def hang(self) -> bool:
        if self.light_for > GOES_WELL:
            self.goes_on.wait(60)
        return False

    def listen(self, moment: Moment) -> None:
        self.told.append((self.camera.now(), moment))

    @property
    def light_for(self) -> float:
        """Seconds until now, or until it went out."""

        return 0.0 if self.came is None else (self.went or time.monotonic()) - self.came

    async def watch(self, most: float) -> None:
        """Note when the light comes on, and when it goes out."""

        until = time.monotonic() + most
        while time.monotonic() < until and self.went is None:
            if self.came is None and self.mac.light:
                self.came = time.monotonic()
            if self.came is not None and not self.mac.light:
                self.went = time.monotonic()
            await asyncio.sleep(0.02)

    async def ask(self, what: Coroutine[Any, Any, Any], most: float = 9.0) -> None:
        """Ask for it, and wait so long for the light to go out."""

        watching = asyncio.create_task(self.watch(most))
        asked = asyncio.create_task(what)
        try:
            self.said = await asyncio.wait_for(asked, most)
        except Refused as refused:
            self.said = refused.why
        except TimeoutError:
            self.said = "nobody has answered"
        self.said_at = time.monotonic()
        await watching
        self.goes_on.set()


def hangs(where: str) -> Use:
    use = Use(Scene(speed=1.0))
    if where == "Vision":
        use.work = use.hang  # type: ignore[method-assign, assignment]
    else:
        use.question = use.hang  # type: ignore[method-assign]
    return use


def wakes(after: float, dark: float = 0.0, *, here: bool = False) -> Use:
    """A camera that needs so long for its first picture, and then for the right light."""

    person = Person(here=lambda t: here, light=lambda t: 0.05 if t < dark else 1.0)
    return Use(Scene(speed=1.0, begins_after=after), person=person)


async def side_by_side() -> dict[str, Use]:
    # Three pictures without anybody take a quarter of a second, and a slow Mac as much for itself.
    glances = {
        "an empty chair": wakes(0.0), "a slow camera": wakes(2.0),
        "a slow camera in the dark": wakes(1.8, 0.2),
        "somebody before a slow camera": wakes(2.0, 0.2, here=True),
    }
    uses = {
        "a look, Vision hangs": hangs("Vision"),
        "a look, a question hangs": hangs("a question"),
        "a breath, Vision hangs": hangs("Vision"),
        "a breath, a question hangs": hangs("a question"),
        "no picture ever": Use(Scene(speed=1.0, frames=0)),
        "no picture any more": Use(Scene(speed=1.0, frames=int(GOES_WELL * 15))),
        "the lid": Use(Scene(speed=1.0, frames=int(GOES_WELL * 15), then="lid")),
        "a pause": Use(Scene(speed=1.0)),
        "a breath": Use(Scene(speed=1.0, frames=8 * 15, then="lid")),
    }
    pause = uses["a pause"]
    pause.question = lambda: pause.light_for > GOES_WELL  # type: ignore[method-assign]
    await asyncio.gather(
        *(
            use.ask(use.camera.follow(use.listen) if "a breath" in name else use.camera.look())
            for name, use in uses.items()
        ),
        *(use.ask(use.camera.there()) for use in glances.values()),
    )
    return uses | glances


@pytest.fixture(scope="module")
def uses() -> dict[str, Use]:
    return asyncio.run(side_by_side())


@pytest.mark.parametrize("what", ["a look", "a breath"])
@pytest.mark.parametrize("where", ["Vision", "a question"])
def test_work_that_stands_still_leaves_no_light_on(
    uses: dict[str, Use], what: str, where: str
) -> None:
    use = uses[f"{what}, {where} hangs"]
    assert use.went is not None and use.light_for < GOES_WELL + 6
    # And whoever waits does not go on waiting.
    assert use.said_at - use.went < 0.5
    busy = "This Mac is too busy."
    assert use.said == (busy if what == "a look" else Followed(NOTHING, NOTHING, ended=busy))


def test_a_camera_without_pictures_is_given_up(uses: dict[str, Use]) -> None:
    never, not_any_more = uses["no picture ever"], uses["no picture any more"]
    assert never.said == not_any_more.said == "The camera sends no picture."
    assert 5.0 - SEEN_LATE <= never.light_for < 7.0
    assert GOES_WELL + 2.0 - SEEN_LATE <= not_any_more.light_for < GOES_WELL + 4.0


def test_what_becomes_of_the_camera_and_of_the_day_is_asked_every_second(
    uses: dict[str, Use],
) -> None:
    assert uses["the lid"].said == "The lid was closed."
    assert uses["a pause"].said == "Cortex is paused."
    for use in (uses["the lid"], uses["a pause"]):
        assert GOES_WELL - SEEN_LATE <= use.light_for < GOES_WELL + 2.2
    well = uses["a breath"]
    assert well.light_for >= 8.0
    for asked in well.asked.values():
        assert well.light_for - 2 <= asked <= well.light_for + 2


def test_an_empty_chair_is_told_also_through_a_camera_that_wakes_up_slowly(
    uses: dict[str, Use],
) -> None:
    """Some take two seconds, and after three there has to be an answer."""

    assert uses["an empty chair"].said == "away"
    assert uses["an empty chair"].light_for < 0.9
    assert uses["a slow camera"].said == uses["a slow camera in the dark"].said == "away"
    assert uses["somebody before a slow camera"].said == "there"


def test_somebody_is_told_of_their_breath_five_times_a_second(uses: dict[str, Use]) -> None:
    """And what they see is never older than a third of a second, but for the way to them. A Mac may
    stand still for a moment once, and nobody can say anything then. So it is asked how it usually is."""

    heard = [(at, moment.points) for at, moment in uses["a breath"].told if moment.points]
    told = [(at, points[-1].at) for at, points in heard]
    gaps = np.diff([at for at, _ in told])
    assert np.median(gaps) == pytest.approx(0.2, abs=0.015), gaps.round(2)
    assert np.mean(gaps < 0.35) > 0.85, gaps.round(2)
    just_come = [at - newest for at, newest in told]
    just_before_the_next = [then[0] - one[1] for one, then in pairwise(told)]
    assert np.median(just_come) < 0.15 and np.median(just_before_the_next) < 0.35


@pytest.mark.parametrize("verb", ["look", "follow"])
@pytest.mark.parametrize("closed", [True, False])
def test_the_light_goes_out_when_the_loop_that_has_asked_is_gone(verb: str, closed: bool) -> None:
    """Nobody calls anything off, as when the daemon's thread has ended by an error."""

    use, loop = Use(Scene(speed=1.0)), asyncio.new_event_loop()
    wish = use.camera.look() if verb == "look" else use.camera.follow(lambda _: None)
    asked = loop.create_task(wish)
    loop.run_until_complete(asyncio.sleep(0.4))
    assert use.mac.light
    if closed:
        loop.close()
    begun = time.monotonic()
    while use.mac.light and time.monotonic() - begun < 9:
        time.sleep(0.02)
    assert time.monotonic() - begun < 1.5
    if not closed:
        loop.run_until_complete(asyncio.gather(asked, return_exceptions=True))
        loop.close()
