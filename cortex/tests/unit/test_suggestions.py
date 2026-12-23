"""One owner says something, one thing at a time, and only when it may.

What is noticed here is always a third failed attempt at a LeetCode problem, because
that takes one look. How long an error has to be there is told in ``test_noticing.py``,
and the whole way from an error to an undo in ``test_story_of_a_suggestion.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC
from typing import Any

import pytest

from cortex.libs.config.settings import InterventionConfig
from cortex.libs.ports.estimate import NoEstimate
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.libs.schemas.leetcode import LeetCodeContext, SubmissionResult
from cortex.services.context_engine import Told
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.spending import OneMac
from cortex.services.noticing import Noticed
from cortex.services.presentation.words import Calendar
from cortex.services.suggesting import Breaks, Gate, Suggestion, Suggestions
from cortex.services.suggesting.suggestions import LOOK, REST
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

    def __init__(self, **settings: Any) -> None:
        self.settings = InterventionConfig.model_validate({"cooldown_seconds": 0, **settings})
        self.wanted = True
        self.idle: float | None = 2.0
        self.problem: LeetCodeContext | None = None
        self.looks = 0
        self.looked_anew = 0
        self.rests = 0
        self.named_by: Mapping[str, str] = {}
        self.hands: float = 60.0
        """Seconds since somebody typed."""
        self.writer: Any = None
        self.study: Any = None
        super().__init__()

    def begin(self) -> None:
        """A new process begins, with what was stored."""

        super().begin()
        self.quiet = Quiet(Shelf(), self.clock, lambda: Calendar(UTC), lambda: None)
        self.limits = OneMac(Shelf(), self.clock)
        self.limits.set_limits(an_hour=self.settings.max_interventions_per_hour, micros=0)
        self.breaks_due = Breaks(self.settings)
        self.suggestions = Suggestions(
            clock=self.clock,
            wanted=lambda: self.wanted,
            idle=lambda: self.idle,
            goal=lambda: "",
            programs=self,
            attempt=lambda context: self.problem,
            gate=Gate(
                self.clock, self.settings, quiet=self.quiet, spending=self.limits,
                estimate=NoEstimate(), surroundings=self,
            ),
            card=self.card,
            consent=self.desk.policy,
            breaks=self.breaks_due,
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

    async def look(self, goal: str, *, anew: bool = False) -> Told:
        self.looks += not anew
        self.looked_anew += anew
        return Told(TaskContext(active_app="chrome", goal=goal), self.named_by)

    def rest(self) -> None:
        self.rests += 1

    # -- as the surroundings ---------------------------------------------

    def on_a_call(self) -> bool:
        return False

    def presenting(self) -> bool:
        return False

    def at_work(self) -> bool:
        return self.hands < 3.0

    # -- as the writer ---------------------------------------------------

    async def better(self, noticed: Noticed, context: TaskContext) -> InterventionPlan | None:
        written = self.writer(noticed)
        return await written if asyncio.iscoroutine(written) else written  # type: ignore[no-any-return]

    # -- the story -------------------------------------------------------

    async def goes_by(self, seconds: float, *, every: float = LOOK) -> None:
        """Let time pass, with a look every ten seconds."""

        for _ in range(max(1, round(seconds / every))):
            self.passes(int(every * 1000))
            await self.desk.coordinator.close_what_is_over()
            await self.card.look_again()
            await self.suggestions.look()

    async def tries(self, problem: str) -> None:
        self.problem = attempt(problem)
        await self.goes_by(LOOK)

    @property
    def counts(self) -> dict[str, int]:
        return {
            what: number
            for what, number in self.helpfulness.summary().get("hard problem", {}).items()
            if number
        }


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


async def test_nobody_is_asked_while_no_suggestions_are_wanted(scene: Scene) -> None:
    scene.wanted = False
    await scene.goes_by(MINUTE)
    assert scene.looks == 0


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


def test_what_has_to_wait_is_said_within_a_second_after_the_hands_have_stopped(
    scene: Scene,
) -> None:
    async def told(time: PlayedTime) -> None:
        await time.passes(1)
        scene.problem, scene.hands = attempt(), 0.0
        await time.passes(60)
        assert scene.shown == []
        looks, anew = scene.looks, scene.looked_anew
        scene.hands = 3.0
        while not scene.shown:
            await time.passes(0.5)
        assert scene.looks - looks <= 1, "the programs are not asked for it every second"
        assert scene.looked_anew == anew + 1, "but once more before it is said"

    began = scene.clock.mono_ns
    story(scene, told)
    assert (scene.clock.mono_ns - began) / 1e9 <= 61 + 1.5


def test_nobody_wakes_up_every_second_for_what_is_to_be_quiet_for_long(scene: Scene) -> None:
    async def told(time: PlayedTime) -> None:
        scene.problem, scene.hands = attempt(), 0.0
        assert len(await time.passes(60.5)) >= 55
        await scene.quiet.hold("quiet", 60)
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
    assert (scene.looked_anew, scene.shown, scene.counts) == (1, [], {})


# -- saying something -------------------------------------------------------


async def test_what_was_noticed_is_offered_with_one_step(scene: Scene) -> None:
    await scene.tries("two-sum")
    assert scene.shown == ["Three failed attempts at Two Sum."]
    [step] = scene.current.manifest.body.actions
    assert step.capability == "open_url"
    assert (scene.view.phase, scene.counts) == ("proposed", {"shown": 1})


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
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 2
    await scene.press("close")
    await scene.goes_by(MINUTE)
    assert len(scene.shown) == 2


async def test_what_may_not_be_said_now_is_noticed_again_later(scene: Scene) -> None:
    await scene.quiet.hold("quiet", 15)
    scene.problem = attempt()
    await scene.goes_by(14 * MINUTE)
    assert scene.shown == []
    assert scene.looks == 84
    await scene.goes_by(MINUTE)
    assert len(scene.shown) == 1


async def test_what_is_no_longer_true_later_is_not_said(scene: Scene) -> None:
    await scene.quiet.hold("quiet", 15)
    await scene.tries("two-sum")
    scene.problem = None
    await scene.goes_by(20 * MINUTE)
    assert scene.shown == []


async def test_what_nobody_could_see_was_not_said(scene: Scene) -> None:
    there, scene.clients.there = scene.clients.there, []
    await scene.tries("two-sum")
    assert (scene.card.taken, scene.counts, scene.shown) == (False, {}, [])
    scene.clients.there = there
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


async def test_what_was_said_counts_against_the_limit() -> None:
    scene = Scene(max_interventions_per_hour=1)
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
    assert len(scene.shown) == 2
    assert scene.counts == {"shown": 2, "done": 1, "kept": 1}


async def agree(scene: Scene, said: str = "made") -> None:
    """Press the button, and let the browser do it."""

    manifest = scene.current.manifest
    scene.desk.name, scene.desk.manifest = manifest.intervention_id, manifest
    [step] = manifest.body.actions
    await scene.press("do")
    await scene.says(scene.browser, **{step.action_id: said})


@pytest.mark.parametrize(
    ("act", "counted"),
    [
        ("close", {"shown": 1, "turned_down": 1}),
        ("run out", {"shown": 1, "run_out": 1}),
        ("pause", {"shown": 1}),
        ("fails", {"shown": 1, "failed": 1}),
    ],
)
async def test_every_end_is_counted_once_for_its_rule(
    scene: Scene, act: str, counted: dict[str, int]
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
    assert (scene.counts, scene.card.taken) == (counted, False)


# -- Claude -----------------------------------------------------------------


async def test_a_better_plan_is_shown_with_the_reasons_of_the_rule() -> None:
    scene = Scene()
    scene.writer = lambda noticed: plan(PAGE, causal_explanation="Because I think so.")
    scene.begin()
    await scene.tries("two-sum")
    assert scene.shown == ["Three attempts, one missed case."]
    assert scene.view.why[0].startswith("Your last submission was judged")
    [step] = scene.current.manifest.body.actions
    assert step.parameters["suggested_action"]["target"] == PAGE.target


@pytest.mark.parametrize(
    "written",
    [
        None,
        plan(None),
        plan(SuggestedAction(action_type="open_url", target="", label="dict")),
        plan(SuggestedAction(action_type="highlight_tab", tab_index=2, label="dict")),
        plan(SuggestedAction(action_type="close_tab", tab_index=2, label="Close it")),
    ],
)
async def test_without_an_exact_step_the_rule_speaks_for_itself(
    written: InterventionPlan | None
) -> None:
    scene = Scene()
    scene.writer = lambda noticed: written
    scene.begin()
    await scene.tries("two-sum")
    assert scene.shown == ["Three failed attempts at Two Sum."]
    assert scene.current.manifest.action_count == 1


async def test_a_pause_pressed_while_claude_writes_holds() -> None:
    scene = Scene()

    async def slowly(noticed: Noticed) -> InterventionPlan:
        await scene.quiet.hold("pause")
        return plan(PAGE)

    scene.writer = slowly
    scene.begin()
    await scene.tries("two-sum")
    assert (scene.shown, scene.window.heard) == ([], [])
    await scene.quiet.resume()
    scene.writer = lambda noticed: None
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


# -- breaks -----------------------------------------------------------------


async def test_a_break_is_offered_once_to_those_who_asked_for_it() -> None:
    scene = Scene(enable_focus_break_reminders=True, focus_break_interval_minutes=15)
    await scene.goes_by(14 * MINUTE)
    assert scene.breaks_offered == 0
    await scene.goes_by(2 * MINUTE)
    assert (scene.breaks_offered, scene.view.title) == (1, "Fifteen minutes of work.")
    await scene.goes_by(30 * MINUTE)
    assert scene.breaks_offered == 1


async def test_nobody_else_is_offered_one(scene: Scene) -> None:
    await scene.goes_by(120 * MINUTE)
    assert scene.breaks_offered == 0


async def test_a_break_waits_for_its_turn_and_comes_first_then() -> None:
    scene = Scene(enable_focus_break_reminders=True, focus_break_interval_minutes=15)
    await scene.quiet.hold("quiet", 20)
    await scene.goes_by(19 * MINUTE)
    assert scene.breaks_offered == 0
    scene.problem = attempt()
    await scene.goes_by(MINUTE)
    assert (scene.breaks_offered, scene.shown) == (1, [])
    await scene.press("close")
    await scene.goes_by(LOOK)
    assert len(scene.shown) == 1


async def test_a_break_nobody_could_see_stays_due() -> None:
    scene = Scene(enable_focus_break_reminders=True, focus_break_interval_minutes=15)
    there, scene.clients.there = scene.clients.there, []
    await scene.goes_by(16 * MINUTE)
    scene.clients.there = there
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
    scene = Scene(max_interventions_per_hour=1)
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
