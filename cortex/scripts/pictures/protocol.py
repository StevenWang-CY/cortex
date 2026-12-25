"""What linked Macs do, recorded from the real code and drawn.

A picture is a timetable: time runs across, every machine is a line, every letter
a stroke from one line to another. Nothing in it is drawn by hand. ``Node`` and
``Relay`` run in the simulator's calm world, where letters take three seconds so
that they can be seen, and what happens is written down. The picture of a mistake
is the same scene with that mistake planted in the code.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

from cortex.link.floor import MARGIN as SAFETY
from cortex.link.relay import FLOOR_MS
from cortex.link.shared import Pause, Shared, Written
from cortex.scripts.pictures.drawing import Letter, Picture, Stretches, Word, by_day_and_night
from cortex.tests.simulation import mistakes
from cortex.tests.simulation.calm import Calm
from cortex.tests.simulation.macs import EPOCH

LETTER_MS = 3_000
STEP_MS = 250
LOOK_AROUND_MS = 10_000


# -- writing down what happens ------------------------------------------------


class Watched(Calm):
    """The calm world, with slow letters and somebody taking notes."""

    def __init__(self, picture: Picture, thick: Callable[[Watched, str], bool]) -> None:
        """``thick`` says when a Mac's line is a thick stroke in this picture."""

        super().__init__()
        self.wait(120_000)
        self.picture = picture
        self._began = self.world.now
        self._thick = thick
        for name in self.names:
            picture.strokes[name] = Stretches()
            picture.asleep[name] = Stretches()
        self._look()

    @property
    def seconds(self) -> float:
        return (self.world.now - self._began) / 1_000

    def go_on(self, seconds: float) -> None:
        """Let time pass. A letter arrives once it has been under way long enough."""

        for _ in range(round(seconds * 1_000 / STEP_MS)):
            self.world.pass_time(STEP_MS)
            for flight in self.world.arrivals():
                if self.world.now - flight.sent_at < LETTER_MS:
                    continue
                empty = flight.body[1].get("entries") == []
                if flight.label in self.picture.about and not empty:
                    sent = (flight.sent_at - self._began) / 1_000
                    letter = Letter(flight.source, flight.target, sent, self.seconds)
                    self.picture.letters.append(letter)
                self._arrive(flight)()
            if self.world.now % LOOK_AROUND_MS == 0:
                for name in self.names:
                    if not self.world.machines[name].asleep:
                        self._tick(name)()
            self._look()
        self.picture.length = self.seconds

    def _look(self) -> None:
        for name in self.names:
            asleep = self.world.machines[name].asleep
            thick = not asleep and self._thick(self, name)
            self.picture.strokes[name].look(self.seconds, thick)
            self.picture.asleep[name].look(self.seconds, asleep)
        floor = self.relay._floor
        granted = floor["holder"] is not None and floor["until"] - EPOCH > self.world.now
        if "relay" in self.picture.granted:
            self.picture.granted["relay"].look(self.seconds, granted, floor["token"])

    def interrupts(self, name: str) -> bool:
        """Cortex would like to say something here. Whether it may."""

        may = self.speak_now(name)
        if may:
            self.picture.rings.append((name, self.seconds))
        return may

    def speak_now(self, name: str) -> bool:
        verdicts = []

        def act(node: Any, now: Any) -> Any:
            verdict, outcome = node.speak("suggestion", now)
            verdicts.append(verdict)
            return outcome

        self._at(name, act)
        return bool(verdicts[0].may)

    def word(
        self, lane: str, text: str, *, at: float | None = None, middle: bool = False, lasting: bool = False
    ) -> None:
        when = self.seconds if at is None else at
        self.picture.words.append(Word(lane, when, text, middle, lasting))


# -- the scenes ---------------------------------------------------------------

TWO_MACS = {"mac1": "MacBook", "relay": "relay", "mac2": "Mac Studio"}


def the_lid(mistake: bool) -> Picture:
    """A lid closes without a word, and another Mac is used meanwhile."""

    how = "with a clock that stops while it sleeps" if mistake else "on a clock that counts sleep"
    end = (
        "The MacBook wakes, believes that it still may speak, and both do."
        if mistake
        else "The MacBook wakes and knows, without asking, that its time is over."
    )
    picture = Picture(
        f"A lid closes. The permission to speak is measured {how}.",
        "The MacBook asks the relay and may speak for ninety seconds. Its lid closes. Mac Studio"
        f" asks, is told to wait, asks again and may speak once the ninety seconds are over. {end}",
        TWO_MACS,
        frozenset({"floor", "please yield", "yield"}),
        granted={"relay": Stretches(), "mac1": Stretches()},
    )
    with mistakes.FOUND_BY_A_SCENE["time asleep is not counted"][0]() if mistake else _nothing():
        macs = Watched(
            picture, lambda macs, name: macs.node(name).floor.held(macs.now(name).steady_ms)
        )
        macs.go_on(8)
        asked = macs.seconds
        macs._sit_down("mac1")()
        macs.go_on(6)
        good_for = FLOOR_MS / 1_000 * (1 - SAFETY)
        picture.granted["mac1"].spans.append([macs.seconds, asked + good_for])
        macs.word("relay", "granted for ninety seconds", at=macs.seconds + 4, lasting=True)
        macs.go_on(18)
        assert macs.interrupts("mac1")
        macs.word("mac1", "speaks", at=macs.seconds + 3)
        macs.go_on(14)
        macs._part("mac1")()
        macs._close_lid("mac1", warned=False)()
        macs.word("mac1", "lid closed", at=(macs.seconds + 147) / 2, middle=True)
        macs.go_on(44)
        macs._sit_down("mac2")()
        macs.go_on(6)
        macs.word("mac2", "not yet", middle=True)
        macs.go_on(5)
        macs._sit_down("mac2")()
        macs.go_on(20)
        assert macs.interrupts("mac2")
        macs.word("mac2", "speaks", at=macs.seconds + 3)
        macs.go_on(26)
        macs._open_lid("mac1")()
        woke = macs.seconds
        if not mistake:
            macs.word("mac1", "knows that it is over", at=woke + 1)
        macs.go_on(9)
        assert macs.interrupts("mac1") is mistake
        macs.go_on(34)
        if mistake:
            macs.word("mac1", "speaks", at=woke + 12)
            picture.highlight = (woke, macs.seconds, "two at once")
    return picture


def the_pause(mistake: bool) -> Picture:
    """Two pauses, and a resume that has seen only one of them.

    The mistake keeps the pause in one register for all Macs, where the latest
    word counts. That is how goals are kept, so the code is there to do it.
    """

    end = (
        "The resume is the latest word, so both Macs go on. The pause made on Mac Studio is gone,"
        " although nobody lifted it."
        if mistake
        else "The resume lifts the pause it has seen. The other one stands, and now reaches the"
        " MacBook."
    )
    picture = Picture(
        "A pause made out of touch, and a resume that comes later.",
        "The MacBook is paused, and Mac Studio with it. Mac Studio loses its network and is paused"
        f" again. The MacBook resumes. Then they are in touch again. {end}",
        TWO_MACS,
        frozenset({"append", "entries"}),
    )

    def paused(macs: Watched, name: str) -> bool:
        node = macs.node(name)
        if mistake:
            return node.state.goal is not None and node.state.goal.value is not None
        return node.quiet(macs.now(name)) is not None

    macs = Watched(picture, paused)

    def pause(name: str, pause_id: str) -> None:
        if mistake:
            _write(macs, name, "paused")
            return
        macs._at(name, lambda node, now: node.pause(pause_id, Pause("pause", now.wall_ms), now))

    macs.go_on(24)
    pause("mac1", "one")
    macs.word("mac1", "Pause")
    macs.go_on(28)
    macs._part("mac2")()
    macs.go_on(16)
    pause("mac2", "two")
    macs.word("mac2", "Pause, out of touch")
    macs.go_on(26)
    if mistake:
        _write(macs, "mac1", None)
    else:
        macs._resume("mac1")()
    macs.word("mac1", "Resume")
    macs.go_on(30)
    macs._rejoin("mac2")()
    macs._dial("mac2")()
    macs.go_on(22)
    if mistake:
        met = picture.strokes["mac2"].spans[-1][1]
        macs.go_on(34)
        picture.highlight = (met, macs.seconds, "nobody lifted this one")
    else:
        macs.word("mac1", "paused on Mac Studio", at=picture.strokes["mac1"].spans[-1][0])
        macs.go_on(34)
    return picture


def _write(macs: Watched, name: str, value: str | None) -> None:
    macs._at(name, lambda node, now: node.share(Shared(goal=Written(value, node.stamp(now))), now))


def _nothing() -> AbstractContextManager[None]:
    return nullcontext()


SCENES: dict[str, Callable[[bool], Picture]] = {"lid": the_lid, "pause": the_pause}


def pictures() -> dict[str, str]:
    """Every scene, with its mistake and without."""

    files: dict[str, str] = {}
    for name, scene in SCENES.items():
        files |= by_day_and_night(f"{name}-mistake", scene(True))
        files |= by_day_and_night(name, scene(False))
    return files
