"""One owner says something, one thing at a time, and only when it may.

What is noticed here is always a third failed attempt at a LeetCode problem, because
that takes one look. How long an error has to be there is told in ``test_noticing.py``,
and the whole way from an error to an undo in ``test_story_of_a_suggestion.py``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC
from typing import Any

import pytest

from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.libs.schemas.leetcode import LeetCodeContext, SubmissionResult
from cortex.libs.schemas.settings import Chosen
from cortex.services.context_engine import Told
from cortex.services.eval.helpfulness import BREAK, How
from cortex.services.keeping.quiet import Quiet
from cortex.services.noticing import Going, HardGoing, Look, Noticed
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import Calendar
from cortex.services.suggesting import Breaks, Gate, Suggestion, Suggestions
from cortex.services.suggesting.gate import APART
from cortex.services.suggesting.moment import AT_REST, Moment
from cortex.services.suggesting.suggestions import LOOK, REST
from cortex.services.suggesting.writer import Written
from cortex.storage.database import StorageError
from cortex.tests.support.limits import Limits
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.suggestion_stage import Stage

MINUTE = 60.0


def attempt(problem: str = "two-sum") -> LeetCodeContext:
    return LeetCodeContext(
        problem_id=problem,
        title="Two Sum",
        tags=["Binary Search"],
        wrong_answer_count=3,
        last_submission_result=SubmissionResult.WRONG_ANSWER,
    )


def plan(step: SuggestedAction | None, **changes: Any) -> InterventionPlan:
    """What Claude might answer."""

    return InterventionPlan(
        **{
            "level": "overlay_only",
            "headline": "Three attempts, one missed case.",
            "situation_summary": "The table is read before the number is put into it.",
            "primary_focus": "Hash tables",
            "micro_steps": [MicroStep.model_validate({"text": "Hash tables"})],
            "ui_plan": UIPlan.model_validate({}),
            "suggested_actions": [] if step is None else [step],
            **changes,
        }
    )


PAGE = SuggestedAction(
    action_type="open_url", target="https://docs.python.org/3/library/stdtypes.html", label="dict"
)


class Scene(Stage):
    """Somebody at a problem, and a card that shows what is said about it."""

    def __init__(self, **chosen: Any) -> None:
        self.chosen = Chosen.model_validate({"offer_breaks": "never", **chosen})
        self.wanted = True
        self.on = False
        """There is an estimate that wants to know what the looks see."""
        self.how_it_goes = Going()
        self.seen: list[Look] = []
        """What the estimate was told of."""
        self.problem: LeetCodeContext | None = None
        self.looks = 0
        self.looked_anew = 0
        self.rests = 0
        self.named_by: Mapping[str, str] = {}
        self.still: float = 60.0
        """Seconds since somebody typed."""
        self.films = False
        """They are in the middle of one."""
        self.said_hard: int | None = None
        self.at_work_since: int | None = None
        """When they began to work."""
        self.writer: Any = None
        self.study: Any = None
        super().__init__()

    def begin(self) -> None:
        """A new process begins, with what was stored."""

        super().begin()
        self.quiet = Quiet(Shelf(), self.clock, lambda: Calendar(UTC), lambda: None)
        self.limits = Limits(self.clock)
        self.limits.set_limits(an_hour=self.chosen.suggestions_an_hour, micros=0)
        self.moment = Moment(self.clock)
        self.breaks_due = Breaks(
            self.shelf, self.clock, line=self, here="here",
            chosen=lambda: self.chosen, hard=lambda: self.said_hard, looks_hard=lambda: False,
            was_taken=lambda: self.helpfulness.taken_up(BREAK),
        )  # fmt: skip
        self.suggestions = Suggestions(
            clock=self.clock, calendar=lambda: Calendar(UTC),
            wanted=lambda: self.wanted,
            off=lambda: self.chosen.reasons_off,
            idle=lambda: self.idle,
            hands=lambda: self.still,
            watches=lambda: self.films,
            goal=lambda: "",
            programs=self,
            attempt=lambda context: self.problem,
            following=Followed(self),
            moment=self.moment,
            gate=Gate(
                self.clock, quiet=self.quiet, spending=self.limits, spoke=lambda: None,
                surroundings=self,
            ),
            card=self.card,
            consent=self.desk.policy,
            spoken=self.helpfulness,
            breaks=self.breaks_due,
            looked=self._looked,
            writer=self if self.writer is not None else None,
            study=self.study,
        )  # fmt: skip

    @property
    def shown(self) -> list[str]:
        """The headlines of what was said, one for each suggestion."""

        return [entry[1] for entry in self.diary if entry[0] == "suggested"]

    @property
    def breaks_offered(self) -> int:
        return self.diary.count(("break",))

    @property
    def current(self) -> Suggestion:
        assert self.card.current is not None
        return self.card.current

    # -- as the programs -------------------------------------------------

    async def learn(self) -> None:
        pass

    async def look(self, goal: str, *, anew: bool = False) -> Told:
        self.looks += not anew
        self.looked_anew += anew
        return Told(TaskContext(active_app="chrome", goal=goal), self.named_by)

    def rest(self) -> None:
        self.rests += 1

    # -- as the surroundings ---------------------------------------------

    def listens(self) -> bool:
        return False

    def presenting(self) -> bool:
        return False

    def hands(self) -> float:
        return self.still

    # -- as the line of the day ------------------------------------------

    @property
    def began(self) -> int:
        return 0

    def stays(self) -> Sequence[Stay]:
        now = self.clock.unix_ms()
        return [Stay("here", now if self.at_work_since is None else self.at_work_since, now)]

    def spoke_elsewhere(self) -> Sequence[int]:
        return ()

    async def _looked(self) -> None:
        pass

    # -- as the writer ---------------------------------------------------

    async def better(self, noticed: Noticed, context: TaskContext) -> Written | None:
        written = self.writer(noticed)
        return await written if asyncio.iscoroutine(written) else written  # type: ignore[no-any-return]

    # -- the story -------------------------------------------------------

    async def goes_by(self, seconds: float, *, every: float = LOOK) -> None:
        """Let time pass, with a look every ten seconds."""

        self.at_work_since = self.clock.unix_ms() if self.at_work_since is None else self.at_work_since
        for _ in range(max(1, round(seconds / every))):
            self.passes(int(every * 1000))
            await self.desk.coordinator.close_what_is_over()
            await self.card.look_again()
            await self.suggestions.look()

    async def tries(self, problem: str) -> None:
        self.problem = attempt(problem)
        await self.goes_by(LOOK)

    @property
    def how(self) -> list[How]:
        """How it was each time that something was said."""

        kept = json.loads(self.shelf.written.get("what_was_said", '{"said": []}'))
        return [How(**said["how"]) for said in kept["said"]]


class Followed:
    """An estimate that a test makes up."""

    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    @property
    def on(self) -> bool:
        return self.scene.on

    def look(self, idle: float | None) -> None:
        wanted = self.scene.wanted or self.scene.on
        assert idle == (self.scene.idle if wanted else None), "nobody asks for it needlessly"

    def saw(self, look: Look, hard: Sequence[HardGoing]) -> None:
        self.scene.seen.append(look)

    def going(self) -> Going:
        return self.scene.how_it_goes


@pytest.fixture
def scene() -> Scene:
    return Scene()


# -- looking ----------------------------------------------------------------


async def test_whoever_is_there_is_looked_after_every_ten_seconds(scene: Scene) -> None:
    assert await scene.suggestions.look() == LOOK == 10.0
    assert (scene.looks, scene.rests) == (1, 0)


@pytest.mark.parametrize("idle", [None, 600.0, 90_000.0])
async def test_nobody_is_asked_while_nobody_is_there(scene: Scene, idle: float | None) -> None:
    scene.idle = idle
    assert await scene.suggestions.look() == REST
    assert (scene.looks, scene.rests) == (0, 1)
    scene.idle = 599.0
    assert await scene.suggestions.look() == LOOK
    assert scene.looks == 1


async def test_nobody_is_asked_while_nobody_wants_to_know(scene: Scene) -> None:
    scene.wanted = False
    await scene.goes_by(MINUTE)
    assert scene.looks == 0


async def test_without_suggestions_the_looks_go_on_for_the_estimate_and_nothing_is_said(
    scene: Scene,
) -> None:
    scene.wanted, scene.on = False, True
    await scene.tries("two-sum")
    await scene.goes_by(MINUTE)
    assert scene.looks == len(scene.seen) == 7
    assert (scene.shown, scene.window.heard) == ([], [])
    scene.wanted = True
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


# -- waiting for the moment -------------------------------------------------


def story(scene: Scene, told: Callable[[PlayedTime], Awaitable[None]]) -> None:
    """Let the loop run by itself, on the clock of the scene."""

    async def whole(time: PlayedTime) -> None:
        time.clock = scene.clock
        looking = asyncio.create_task(scene.suggestions.run())
        try:
            await told(time)
        finally:
            looking.cancel()
            await asyncio.gather(looking, return_exceptions=True)

    in_played_time(whole)


def test_a_look_that_fails_is_not_the_last_one(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[str] = []

    async def broken(goal: str, *, anew: bool = False) -> Told:
        tried.append(goal)
        raise RuntimeError("nobody expected this")

    monkeypatch.setattr(scene, "look", broken)

    async def told(time: PlayedTime) -> None:
        await time.passes(35)

    story(scene, told)
    assert len(tried) == 4


def test_what_has_to_wait_is_said_within_a_second_after_a_step_is_over(scene: Scene) -> None:
    async def told(time: PlayedTime) -> None:
        await time.passes(1)
        scene.problem, scene.still = attempt(), 4.0
        await time.passes(60)
        assert scene.shown == [], "their hands rest between two lines, and nothing is over"
        looks, anew = scene.looks, scene.looked_anew
        scene.moment.step()
        while not scene.shown:
            await time.passes(0.5)
        assert scene.looks - looks <= 1, "the programs are not asked for it every second"
        assert scene.looked_anew == anew + 1, "but once more before it is said"

    began = scene.clock.mono_ns
    story(scene, told)
    assert (scene.clock.mono_ns - began) / 1e9 <= 61 + 1.5


def test_while_somebody_types_it_is_asked_again_only_once_they_could_have_stopped(
    scene: Scene,
) -> None:
    async def told(time: PlayedTime) -> None:
        scene.problem, scene.still = attempt(), 0.0
        assert 15 <= len(await time.passes(60.5)) <= 32
        scene.still = AT_REST
        await time.passes(3.5)
        assert len(scene.shown) == 1

    story(scene, told)


@pytest.mark.parametrize("why", ["quiet", "said a moment ago", "enough"])
def test_nobody_wakes_up_every_second_for_what_may_not_be_said_for_long(
    scene: Scene, why: str
) -> None:
    async def told(time: PlayedTime) -> None:
        match why:
            case "quiet":
                await scene.quiet.hold("quiet", 60)
            case "said a moment ago":
                await scene.tries("three-sum")
                await scene.press("close")
            case "enough":
                scene.limits.set_limits(an_hour=0, micros=0)
        scene.problem, scene.still = attempt(), 0.0
        await time.passes(10)
        assert len(await time.passes(60.5)) <= 7
        scene.wanted = False
        await time.passes(10)
        assert len(await time.passes(60.5)) <= 3

    story(scene, told)


def test_nobody_wakes_up_every_second_while_there_is_something_on_the_card(scene: Scene) -> None:
    async def told(time: PlayedTime) -> None:
        scene.problem = attempt()
        await time.passes(1)
        assert len(scene.shown) == 1
        scene.problem = attempt("three-sum")
        assert len(await time.passes(60.5)) <= 7

    story(scene, told)


async def test_what_is_no_longer_so_in_the_last_moment_is_not_said(scene: Scene) -> None:
    look = scene.look

    async def solved_meanwhile(goal: str, *, anew: bool = False) -> Told:
        if anew:
            scene.problem = None
        return await look(goal, anew=anew)

    scene.look = solved_meanwhile  # type: ignore[method-assign]
    await scene.tries("two-sum")
    assert (scene.looked_anew, scene.shown, scene.how) == (1, [], [])


async def test_nobody_is_spoken_to_in_the_middle_of_a_line_however_long_it_waits(
    scene: Scene,
) -> None:
    scene.still = 9.0
    await scene.tries("two-sum")
    await scene.goes_by(20 * MINUTE)
    assert scene.shown == []
    scene.still = AT_REST
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1
    assert scene.view.why[-1] == "Cortex waited twenty minutes until your hands rested."
    assert scene.how == [How(waited=1210, moment="hands at rest")]


async def test_a_wait_that_a_step_has_ended_is_told_so(scene: Scene) -> None:
    scene.still = 4.0
    await scene.tries("two-sum")
    await scene.goes_by(3 * MINUTE)
    scene.moment.step()
    await scene.goes_by(1, every=1)
    assert scene.view.why[-1] == "Cortex waited three minutes until you had finished a step."


async def test_it_does_not_come_in_the_second_in_which_a_quiet_hour_is_over(scene: Scene) -> None:
    """There was no moment to wait for as long as nothing could be said."""

    scene.still = 4.0
    await scene.quiet.hold("quiet", 60)
    await scene.tries("two-sum")
    await scene.goes_by(60 * MINUTE)
    assert scene.shown == []
    await scene.goes_by(90)
    assert scene.shown == [], "they are in the middle of something"
    scene.still = AT_REST
    await scene.goes_by(1, every=1)
    assert len(scene.shown) == 1
    assert "waited" not in " ".join(scene.view.why)


@pytest.mark.parametrize("why", ["listens", "presenting"])
async def test_a_call_is_no_wait_for_their_hands(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """Cortex says nothing in it whatever they do. So nobody reads that it waited for an hour."""

    with monkeypatch.context() as call:
        call.setattr(scene, why, lambda: True)
        await scene.tries("two-sum")
        await scene.goes_by(40 * MINUTE)
        assert scene.shown == []
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1
    assert "waited" not in " ".join(scene.view.why)


async def test_a_short_wait_is_not_worth_a_word(scene: Scene) -> None:
    scene.still = 4.0
    await scene.tries("two-sum")
    await scene.goes_by(110)
    scene.still = AT_REST
    await scene.goes_by(1, every=1)
    assert "waited" not in " ".join(scene.view.why)
    assert scene.how == [How(waited=111, moment="hands at rest")]


async def test_nothing_is_kept_of_what_was_gone_before_its_moment_came(scene: Scene) -> None:
    scene.still = 4.0
    await scene.tries("two-sum")
    await scene.goes_by(200)
    scene.problem = None
    await scene.goes_by(LOOK)
    scene.problem = attempt()
    await scene.goes_by(MINUTE)
    scene.still = AT_REST
    await scene.goes_by(LOOK)
    assert scene.how == [How(waited=60, moment="hands at rest")], "it begins to wait anew"


async def test_whoever_says_that_it_is_hard_going_hears_of_it_sooner_and_reads_why(
    scene: Scene,
) -> None:
    scene.problem = attempt().model_copy(update={"wrong_answer_count": 2})
    await scene.goes_by(MINUTE)
    assert scene.shown == []
    scene.how_it_goes = Going(hard=True)
    await scene.goes_by(LOOK)
    assert scene.shown == ["Two failed attempts at Two Sum."]
    assert scene.view.why[-1] == "Sooner than usual, because you said that it is hard going."
    assert scene.how == [How(waited=0, moment="hands at rest", hard=True)]


async def test_once_everything_is_erased_nothing_is_known_of_what_waited(scene: Scene) -> None:
    scene.still = 4.0
    scene.moment.step(failed=True)
    await scene.tries("two-sum")
    await scene.goes_by(MINUTE)
    scene.suggestions.forget()
    scene.problem, scene.still = None, 60.0
    await scene.suggestions.say()
    assert (scene.shown, scene.moment.failed) == ([], None)


async def test_a_reason_that_is_switched_off_is_none(scene: Scene) -> None:
    scene.chosen = Chosen(reasons_off=("hard problem",))
    await scene.tries("two-sum")
    await scene.goes_by(10 * MINUTE)
    assert scene.shown == []
    scene.chosen = Chosen()
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


async def test_a_reason_that_somebody_lets_pass_three_times_is_silent(scene: Scene) -> None:
    for problem in ("two-sum", "three-sum", "four-sum"):
        await scene.tries(problem)
        await scene.press("close")
        scene.problem = None
        await scene.goes_by(60 * MINUTE, every=MINUTE)
    await scene.tries("five-sum")
    await scene.goes_by(24 * 60 * MINUTE, every=MINUTE)
    assert len(scene.shown) == 3
    await scene.helpfulness.speak_again("hard problem")
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 4


async def test_what_was_said_before_a_restart_is_not_said_again(scene: Scene) -> None:
    await scene.tries("two-sum")
    await scene.press("close")
    scene.begin()
    await scene.card.recover()
    await scene.goes_by(239 * MINUTE, every=MINUTE)
    assert len(scene.shown) == 1
    await scene.goes_by(MINUTE)
    assert len(scene.shown) == 2


# -- saying something -------------------------------------------------------


async def test_what_was_noticed_is_offered_with_one_step(scene: Scene) -> None:
    await scene.tries("two-sum")
    assert scene.shown == ["Three failed attempts at Two Sum."]
    [step] = scene.current.manifest.body.actions
    assert step.capability == "open_url"
    assert (scene.view.phase, scene.remembered) == ("proposed", [("hard problem", None)])


async def test_whoever_named_a_tab_is_remembered_with_the_suggestion(scene: Scene) -> None:
    scene.named_by = {"browser": "browser_1"}
    await scene.tries("two-sum")
    assert scene.current.hands == {"browser": "browser_1"}


async def test_one_thing_at_a_time_and_nothing_twice(scene: Scene) -> None:
    await scene.tries("two-sum")
    await scene.tries("three-sum")
    await scene.goes_by(MINUTE)
    assert len(scene.shown) == 1
    await scene.press("close")
    await scene.goes_by(APART - LOOK)
    assert len(scene.shown) == 1, "ten minutes are between two"
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 2
    await scene.press("close")
    await scene.goes_by(20 * MINUTE)
    assert len(scene.shown) == 2


async def test_what_was_noticed_beside_a_card_does_not_come_as_soon_as_that_goes(
    scene: Scene,
) -> None:
    await scene.card.offer_break(90 * 60_000, scene.ask)
    await scene.tries("two-sum")
    await scene.goes_by(10 * MINUTE)
    assert not scene.card.taken
    await scene.goes_by(APART - 3 * LOOK)
    assert scene.shown == []
    await scene.goes_by(3 * LOOK)
    assert len(scene.shown) == 1


async def test_what_may_not_be_said_now_is_noticed_again_later(scene: Scene) -> None:
    await scene.quiet.hold("quiet", 15)
    scene.problem = attempt()
    await scene.goes_by(14 * MINUTE)
    assert scene.shown == []
    assert scene.looks == 84
    await scene.goes_by(MINUTE)
    assert len(scene.shown) == 1


async def test_what_cannot_be_written_down_waits_until_there_is_room(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A full disk is no mistake of ours, and one line about it is enough."""

    async def full(*_: Any) -> None:
        raise StorageError("the disk is full")

    monkeypatch.setattr(scene.desk.coordinator, "register_proposal", full)
    await scene.tries("two-sum")
    assert scene.shown == []
    assert [(line.levelname, line.exc_info) for line in caplog.records] == [("WARNING", None)]
    monkeypatch.undo()
    await scene.goes_by(LOOK)
    assert scene.shown == ["Three failed attempts at Two Sum."]


async def test_what_is_no_longer_true_later_is_not_said(scene: Scene) -> None:
    await scene.quiet.hold("quiet", 15)
    await scene.tries("two-sum")
    scene.problem = None
    await scene.goes_by(20 * MINUTE)
    assert scene.shown == []


async def test_what_nobody_could_see_was_not_said(scene: Scene) -> None:
    there, scene.clients.there = scene.clients.there, []
    await scene.tries("two-sum")
    assert (scene.card.taken, scene.how, scene.shown) == (False, [], [])
    scene.clients.there = there
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


async def test_what_was_said_counts_against_the_limit() -> None:
    scene = Scene(suggestions_an_hour=1)
    await scene.tries("two-sum")
    await scene.press("close")
    scene.problem = attempt("three-sum")
    await scene.goes_by(60 * MINUTE)
    assert len(scene.shown) == 1
    await scene.goes_by(3 * MINUTE)
    assert len(scene.shown) == 2


async def test_what_was_done_keeps_the_place_until_it_cannot_be_undone(scene: Scene) -> None:
    await scene.tries("two-sum")
    await agree(scene)
    scene.problem = attempt("three-sum")
    await scene.goes_by(4 * MINUTE)
    assert (len(scene.shown), scene.view.phase) == (1, "done")
    await scene.goes_by(MINUTE + LOOK)
    assert (scene.card.taken, scene.remembered) == (False, [("hard problem", "kept")])
    await scene.goes_by(APART)
    assert len(scene.shown) == 2


async def agree(scene: Scene, said: str = "made") -> None:
    """Press the button, and let the browser do it."""

    manifest = scene.current.manifest
    scene.desk.name, scene.desk.manifest = manifest.intervention_id, manifest
    [step] = manifest.body.actions
    await scene.press("do")
    await scene.says(scene.browser, **{step.action_id: said})


@pytest.mark.parametrize(
    ("act", "became"),
    [("close", "turned_down"), ("run out", "run_out"), ("pause", None), ("fails", "failed")],
)
async def test_every_end_is_remembered_with_its_reason(
    scene: Scene, act: str, became: str | None
) -> None:
    await scene.tries("two-sum")
    scene.problem = None
    match act:
        case "close":
            await scene.press("close")
        case "pause":
            await scene.card.withdraw("paused")
        case "fails":
            await agree(scene, "failed")
    await scene.goes_by(60 * MINUTE)
    assert (scene.remembered, scene.card.taken) == ([("hard problem", became)], False)


# -- Claude -----------------------------------------------------------------


async def test_a_better_plan_is_shown_and_known_as_what_came_of_that_request() -> None:
    scene = Scene()
    scene.writer = lambda noticed: Written("ask_1", plan(PAGE))
    scene.begin()
    await scene.tries("two-sum")
    assert scene.shown == ["Three attempts, one missed case."]
    [step] = scene.current.manifest.body.actions
    assert step.parameters["suggested_action"]["target"] == PAGE.target
    assert scene.current.asked == "ask_1"
    assert scene.current.facts is not None and scene.current.facts.rule == "hard problem"


@pytest.mark.parametrize(
    ("written", "asked"),
    [
        (None, ""),
        (Written(), ""),
        (Written("ask_1"), "ask_1"),
        (Written("ask_1", plan(None)), "ask_1"),
        (Written("ask_1", plan(PAGE.model_copy(update={"target": ""}))), "ask_1"),
        (Written("ask_1", plan(PAGE.model_copy(update={"action_type": "close_tab"}))), "ask_1"),
    ],
    ids=["nobody asked", "it did not go", "no answer", "no step", "no page", "something else"],
)
async def test_without_an_exact_step_the_rule_speaks_for_itself(
    written: Written | None, asked: str
) -> None:
    scene = Scene()
    scene.writer = lambda noticed: written
    scene.begin()
    await scene.tries("two-sum")
    assert scene.shown == ["Three failed attempts at Two Sum."]
    assert (scene.current.manifest.action_count, scene.current.asked) == (1, asked)


@pytest.mark.parametrize("wrote", [plan(PAGE), None], ids=["a better plan", "nothing"])
async def test_what_is_over_by_the_time_claude_has_written_is_not_said(
    wrote: InterventionPlan | None,
) -> None:
    """Their last attempt was the right one. Neither Claude nor the rule has anything to say."""

    scene = Scene()

    async def slowly(noticed: Noticed) -> Written:
        scene.problem = None
        return Written("ask_1", wrote)

    scene.writer = slowly
    scene.begin()
    await scene.tries("two-sum")
    assert (scene.shown, scene.window.heard, scene.card.taken) == ([], [], False)


async def test_if_nobody_was_asked_nobody_looks_a_second_time() -> None:
    scene = Scene()
    scene.writer = lambda noticed: None
    scene.begin()
    await scene.tries("two-sum")
    assert (scene.shown, scene.looked_anew) == (["Three failed attempts at Two Sum."], 1)


async def test_a_pause_pressed_while_claude_writes_holds() -> None:
    scene = Scene()

    async def slowly(noticed: Noticed) -> Written:
        await scene.quiet.hold("pause")
        scene.wanted = False
        return Written("ask_1", plan(PAGE))

    scene.writer = slowly
    scene.begin()
    await scene.tries("two-sum")
    assert (scene.shown, scene.window.heard) == ([], [])
    assert scene.looked_anew == 1, "and no program is asked what is in front of them"
    await scene.quiet.resume()
    scene.wanted, scene.writer = True, lambda noticed: None
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


# -- breaks -----------------------------------------------------------------


async def test_whoever_asked_for_it_is_told_every_so_many_minutes_without_a_wait() -> None:
    scene = Scene(offer_breaks="every", break_after_minutes=15)
    scene.still = 4.0
    await scene.goes_by(14 * MINUTE + 50)
    assert scene.breaks_offered == 0
    await scene.goes_by(LOOK)
    assert (scene.breaks_offered, scene.view.title) == (1, "Fifteen minutes without a break.")
    await scene.goes_by(14 * MINUTE + 50)
    assert scene.breaks_offered == 1
    await scene.goes_by(LOOK)
    assert (scene.breaks_offered, scene.remembered) == (2, [(BREAK, "run_out"), (BREAK, None)])


async def test_nobody_is_offered_one_who_wants_none(scene: Scene) -> None:
    await scene.goes_by(120 * MINUTE)
    assert scene.breaks_offered == 0


async def test_now_and_then_one_comes_when_their_hands_rest() -> None:
    scene = Scene(offer_breaks="now and then")
    scene.still = 4.0
    await scene.goes_by(93 * MINUTE)
    scene.moment.step()
    await scene.goes_by(1, every=1)
    assert scene.breaks_offered == 0, "that a step is over is no moment for a break"
    scene.still = AT_REST
    await scene.goes_by(1, every=1)
    assert (scene.breaks_offered, scene.view.title) == (1, "One hour thirty-five without a break.")
    assert scene.view.why == ()
    assert scene.how == [How(waited=182, moment="hands at rest")]


async def test_nobody_needs_a_break_from_a_film() -> None:
    scene = Scene(offer_breaks="now and then")
    scene.films = True
    await scene.goes_by(130 * MINUTE)
    assert scene.breaks_offered == 0
    scene.films = False
    await scene.goes_by(LOOK)
    assert scene.breaks_offered == 1


async def test_a_break_is_known_as_offered_before_anybody_sees_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whoever starts Cortex again in that moment is not offered the same one once more."""

    scene = Scene(offer_breaks="now and then")
    known: list[int] = []
    monkeypatch.setattr(
        scene.card, "_say",
        lambda view: known.append(len(json.loads(scene.shelf.written["breaks"])["offers"])),
    )  # fmt: skip
    await scene.goes_by(90 * MINUTE)
    assert known == [1]


async def test_nobody_is_offered_a_break_who_may_have_left() -> None:
    """It would be the only one of the day, and nobody would see it."""

    scene = Scene(offer_breaks="now and then")
    await scene.goes_by(89 * MINUTE)
    scene.idle = 61.0
    await scene.goes_by(4 * MINUTE)
    assert scene.breaks_offered == 0


async def test_a_break_comes_before_the_rest_and_keeps_its_distance_as_well() -> None:
    scene = Scene(offer_breaks="now and then")
    await scene.quiet.hold("quiet", 100)
    await scene.goes_by(99 * MINUTE)
    scene.problem = attempt()
    await scene.goes_by(MINUTE)
    assert (scene.breaks_offered, scene.shown) == (1, []), "it is a good moment for both"
    await scene.press("close")
    await scene.goes_by(APART - LOOK)
    assert scene.shown == []
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


@pytest.mark.parametrize("against", ["elsewhere", "out of touch", "not here"])
async def test_of_several_macs_only_one_says_anything(against: str) -> None:
    """Neither a suggestion nor a break that somebody has asked for, although that takes nothing from
    the limit."""

    scene = Scene(offer_breaks="every", break_after_minutes=15)
    scene.limits.against = against
    await scene.goes_by(20 * 60)
    await scene.tries("two-sum")
    assert scene.breaks_offered == 0 and scene.shown == []
    scene.limits.against = ""
    await scene.goes_by(LOOK)
    assert scene.breaks_offered == 1


async def test_a_break_takes_one_of_the_suggestions_of_the_hour_and_waits_for_one() -> None:
    scene = Scene(offer_breaks="now and then", suggestions_an_hour=1)
    await scene.goes_by(80 * MINUTE)
    await scene.tries("two-sum")
    await scene.press("close")
    scene.problem = None
    await scene.goes_by(50 * MINUTE)
    assert (len(scene.shown), scene.breaks_offered) == (1, 0), "it is due, and enough was said"
    await scene.goes_by(20 * MINUTE)
    assert scene.breaks_offered == 1
    await scene.press("close")
    scene.problem = attempt("three-sum")
    await scene.goes_by(50 * MINUTE)
    assert len(scene.shown) == 1
    await scene.goes_by(20 * MINUTE)
    assert len(scene.shown) == 2


async def test_a_break_nobody_could_see_stays_due() -> None:
    scene = Scene(offer_breaks="every", break_after_minutes=15)
    there, scene.clients.there = scene.clients.there, []
    await scene.goes_by(16 * MINUTE)
    scene.clients.there = there
    await scene.goes_by(LOOK)
    assert scene.breaks_offered == 1


async def test_a_silence_about_breaks_holds_for_those_that_nobody_asked_for() -> None:
    scene = Scene(offer_breaks="now and then")
    for day in range(3):
        await scene.helpfulness.shown(f"break_{day}", "break")
        await scene.helpfulness.ended(f"break_{day}", "turned_down")
    await scene.goes_by(120 * MINUTE)
    assert scene.breaks_offered == 0
    scene.chosen = Chosen(offer_breaks="every", break_after_minutes=15)
    await scene.goes_by(LOOK)
    assert scene.breaks_offered == 1


# -- a study ----------------------------------------------------------------


class Coin:
    """A study that draws what a test tells it to."""

    def __init__(self, *speaks: bool) -> None:
        self.speaks = list(speaks)
        self.drawn: list[str] = []

    async def draw(self, noticed: Noticed, context: TaskContext) -> Coin.Side:
        return Coin.Side(self, self.speaks.pop(0))

    class Side:
        def __init__(self, coin: Coin, speak: bool) -> None:
            self.coin, self.speak = coin, speak

        async def shown(self, suggestion: str) -> None:
            self.coin.drawn.append(f"shown {suggestion}")

        async def not_shown(self, why: str) -> None:
            self.coin.drawn.append(f"not shown: {why}")


async def test_whoever_draws_silence_hears_nothing_and_it_counts_as_said() -> None:
    scene = Scene(suggestions_an_hour=1)
    scene.study = Coin(False, True)
    scene.begin()
    scene.problem = attempt()
    await scene.goes_by(30 * MINUTE)
    assert scene.shown == []
    assert scene.study.speaks == [True]
    scene.problem = attempt("three-sum")
    await scene.goes_by(32 * MINUTE)
    assert len(scene.shown) == 1
    assert scene.study.drawn == [f"shown {scene.current.id}"]


async def test_the_next_one_keeps_its_distance_to_a_draw_of_silence_as_well() -> None:
    scene = Scene()
    scene.study = Coin(False, True)
    scene.begin()
    await scene.tries("two-sum")
    scene.problem = attempt("three-sum")
    await scene.goes_by(APART - LOOK)
    assert scene.study.speaks == [True]
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


async def test_the_study_hears_if_nothing_could_be_shown() -> None:
    scene = Scene()
    scene.study = Coin(True)
    scene.clients.there.clear()
    scene.begin()
    await scene.tries("two-sum")
    assert scene.study.drawn == ["not shown: nobody could see it"]


async def test_nothing_is_drawn_while_the_gate_is_closed() -> None:
    scene = Scene()
    scene.study = Coin(True)
    scene.begin()
    await scene.quiet.hold("pause")
    await scene.tries("two-sum")
    assert scene.study.speaks == [True]
