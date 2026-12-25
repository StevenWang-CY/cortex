"""Somebody reads a request before it goes, and sees what comes of it. Nothing goes without that."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine
from dataclasses import replace
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.ports.spending import Spent, Verdict
from cortex.libs.schemas.context import EditorContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.views import RequestAct, RequestView
from cortex.services import asking
from cortex.services.asking import THE_EXAMPLE, Asking
from cortex.services.claude import Claude
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.plan_draft import PlanDraft, draft_to_plan
from cortex.services.llm_engine.standing import Ahead
from cortex.tests.support.claude import AGREED, ANSWER, EDITOR, FACTS, KEY, Paper
from cortex.tests.support.planner import PlayedPlanner
from cortex.tests.support.shelf import Shelf

LOOKS: float = 0.002


def answered(outbound: Outbound) -> InterventionPlan:
    return draft_to_plan(PlanDraft.model_validate(ANSWER), outbound.words)


class Card:
    """Takes an answer, if the suggestion is still there."""

    def __init__(self) -> None:
        self.takes = True
        self.answers: list[tuple[str, InterventionPlan, str]] = []
        self.read_about: list[str] = []

    async def answer(self, name: str, plan: InterventionPlan, request: str) -> bool:
        self.answers.append((name, plan, request))
        return self.takes

    async def read(self, name: str) -> None:
        self.read_about.append(name)


class World:
    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.planner, self.card = PlayedPlanner(answered), Card()
        self.tasks: list[asyncio.Task[object]] = []
        self.told: list[RequestView] = []
        self.in_sight: EditorContext | None = EDITOR
        self.looked = 0
        self.editor_may_answer = asyncio.Event()
        self.editor_may_answer.set()
        self.code = self.others_see = False
        self.room = Verdict(True)
        config = LLMConfig(privacy=AGREED)
        self.claude = Claude(
            lambda: config, self.clock, self, self.spawn, store=Shelf(), book=Paper(),
            code=lambda: self.code, ahead=Ahead(lambda: None, lambda: ""), build=self.planner,
        )  # fmt: skip
        self.claude.choose()
        self.asking = Asking(
            self.clock, self.claude, self.card, code=lambda: self.code, editor=self.look,
            watched=lambda: self.others_see, say=self.told.append, spawn=self.spawn,
        )  # fmt: skip

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        self.tasks.append(asyncio.create_task(work, name=name))
        return self.tasks[-1]

    async def look(self) -> EditorContext | None:
        self.looked += 1
        await self.editor_may_answer.wait()
        return self.in_sight

    # Somebody keeps account.

    def fits(self, micros: int) -> Verdict:
        return self.room

    def spent(self) -> Spent:
        return Spent(0, None)

    async def reserve(self, micros: int) -> bool:
        return self.room.may

    async def settle(self, reserved: int, spent: int) -> None:
        """Nothing is ever sent here."""

    # What somebody does.

    async def shows(self, about: str = "int_1", facts: Facts | None = FACTS) -> RequestView:
        return await self.asking.show(about, facts if about else None)

    async def reads_an_example(self) -> RequestView:
        return await self.asking.show(THE_EXAMPLE)

    async def sends(self, view: RequestView) -> RequestView:
        return await self.asking.send(view.id, view.about)

    async def until(self, phase: str) -> RequestView:
        """The last document, once it is of this phase."""

        async with asyncio.timeout(5):
            while not self.told or self.told[-1].phase != phase:
                await asyncio.sleep(LOOKS)
        return self.told[-1]

    def wait(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1e9))


@pytest.fixture
async def world(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    monkeypatch.setattr(asking, "LOOK", LOOKS)
    world = World()
    yield world
    for task in world.tasks:
        task.cancel()
    await asyncio.gather(*world.tasks, return_exceptions=True)


# -- shown --------------------------------------------------------------------


async def test_what_is_shown_has_every_word_and_nothing_goes(world: World) -> None:
    view = await world.shows()
    assert (view.phase, view.about, view.send) == ("shown", "int_1", "Send it once")
    assert view.words.split("\n") == [
        "The same error for eight minutes.",
        "parser.py, line 88 (Pyright, reportCallIssue): 'str' object is not callable",
        "Cortex would open reportCallIssue in the Pyright manual, github.com.",
    ]
    assert (world.told, world.planner.sent) == ([view], [])


async def test_the_editor_is_asked_only_if_the_code_may_go_along(world: World) -> None:
    without = await world.shows()
    assert world.looked == 0 and "The code in sight" not in without.words
    world.code = True
    with_it = await world.shows()
    assert world.looked == 1 and "88      return str(count)" in with_it.words
    world.in_sight = None
    assert "There is none now" in (await world.shows()).code


async def test_whoever_waits_for_the_editor_sees_that_something_is_being_done(world: World) -> None:
    world.code = True
    world.editor_may_answer.clear()
    showing = asyncio.create_task(world.shows())
    before = await world.until("preparing")
    world.editor_may_answer.set()
    view = await showing
    assert (before.title, before.about, view.phase) == ("One moment.", "int_1", "shown")
    assert before.rev < view.rev


async def test_the_last_one_that_somebody_wants_is_the_one_that_stands_there(world: World) -> None:
    """They press the switch twice while the editor has not answered the first question yet."""

    world.code = True
    world.editor_may_answer.clear()
    first = asyncio.create_task(world.shows())
    await asyncio.sleep(0.01)
    second = asyncio.create_task(world.shows())
    await asyncio.sleep(0.01)
    world.editor_may_answer.set()
    views = [await first, await second]
    assert {view.id for view in views if view.phase == "shown"} == {world.told[-1].id}
    assert [view.id for view in world.asking.documents()] == [world.told[-1].id]


async def test_whoever_reads_one_sees_at_once_what_the_switch_does(world: World) -> None:
    before, example = await world.shows(), await world.reads_an_example()
    world.code = True
    world.asking.make_anew()
    async with asyncio.timeout(5):
        while not all("88      return" in view.words for view in world.asking.documents()):
            await asyncio.sleep(LOOKS)
    assert {view.about for view in world.asking.documents()} == {"int_1", THE_EXAMPLE}
    for old in (before, example):
        assert (await world.sends(old)).phase == "failed", "another one stands there by now"
    assert world.planner.sent == []


async def test_only_the_newest_can_be_sent(world: World) -> None:
    old, new = await world.shows(), await world.shows()
    refused = await world.sends(old)
    assert (refused.phase, refused.title) == ("failed", "It did not go.")
    assert world.planner.sent == []
    assert (await world.sends(new)).phase == "gone"


async def test_both_places_have_one_of_their_own(world: World) -> None:
    """Somebody reads the example in Settings, and asks about the card meanwhile."""

    example, card = await world.reads_an_example(), await world.shows()
    assert {view.about for view in world.asking.documents()} == {THE_EXAMPLE, "int_1"}
    assert (await world.sends(card)).phase == "gone"
    [left] = world.asking.documents()
    assert left.id == example.id


async def test_if_there_is_nothing_to_show_it_says_why(world: World) -> None:
    world.planner.state = "credentials_missing"
    view = await world.shows()
    assert (view.phase, view.words, view.send) == ("nothing", "", "")
    assert (view.text, view.again) == ("Claude needs a key or a sign-in first.", "")
    world.planner.state = "ready"
    view = await world.shows("int_9", facts=None)
    assert (view.phase, view.text) == ("nothing", "The suggestion is over by now.")


async def test_what_cortex_itself_gets_wrong_is_said_and_can_be_tried_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def breaks(*_: object) -> Outbound:
        raise RuntimeError("somebody's words")

    monkeypatch.setattr(world.claude, "prepare", breaks)
    view = await world.shows()
    assert (view.phase, view.again) == ("nothing", "Show it anew")
    assert "somebody's words" not in view.text


async def test_without_room_below_the_limit_it_can_be_read_and_not_sent(world: World) -> None:
    world.room = Verdict(False, "enough")
    view = await world.shows()
    assert (view.phase, view.send, view.note) == (
        "shown", "", "There is no room for it below your limit.",
    )  # fmt: skip
    world.room = Verdict(True)
    assert (await world.shows()).send == "Send it once"


# -- time ----------------------------------------------------------------------


async def test_it_says_when_its_time_is_over_and_nothing_before_that(world: World) -> None:
    view = await world.shows()
    world.wait(599)
    await asyncio.sleep(10 * LOOKS)
    assert world.told == [view], "nobody is hurried"
    world.wait(1)
    last = await world.until("over")
    assert (last.send, last.again, last.words) == ("", "Show it anew", view.words)
    assert last.note == "Its time is over. Nothing was sent."
    late = await world.sends(view)
    assert (late.title, late.text) == ("It did not go.", "Its time was over.")
    assert world.planner.sent == []


async def test_its_time_goes_on_while_the_mac_sleeps(world: World) -> None:
    await world.shows()
    world.clock.sleep(3_600_000)
    assert (await world.until("over")).note == "Its time is over. Nothing was sent."


# -- sent ----------------------------------------------------------------------


async def test_what_was_read_goes_and_the_answer_is_on_the_card(world: World) -> None:
    view = await world.shows()
    world.planner.may_answer.clear()
    sending = asyncio.create_task(world.sends(view))
    on_its_way = await world.until("sending")
    assert (on_its_way.words, on_its_way.send) == (view.words, "")
    assert on_its_way.title == "This is on its way to Claude."
    world.planner.may_answer.set()
    done = await sending
    [went] = world.planner.sent
    assert (went.words, went.name) == (view.words, view.id)
    [(name, plan, request)] = world.card.answers
    assert (name, plan.headline, request) == ("int_1", ANSWER["headline"], view.id)
    assert (done.phase, world.asking.documents()) == ("gone", ())
    # A second press on the same button finds nothing.
    assert (await world.sends(view)).phase == "failed"
    assert len(world.planner.sent) == 1


async def test_what_was_read_goes_although_something_else_is_there_by_now(world: World) -> None:
    """Whatever somebody types meanwhile. Only what they have read may go."""

    world.code = True
    view = await world.shows()
    world.in_sight = EDITOR.model_copy(update={"visible_code": "a_word_that_nobody_has_read"})
    await world.sends(view)
    assert [one.words for one in world.planner.sent] == [view.words]


async def test_if_the_card_cannot_take_the_answer_it_says_where_that_is(world: World) -> None:
    world.card.takes = False
    done = await world.sends(await world.shows())
    assert (done.phase, done.title, done.again) == ("failed", "The suggestion is over.", "")
    assert done.text.endswith("The answer is in Settings, under Claude.")


@pytest.mark.parametrize(
    ("error", "title", "text", "again"),
    [
        (
            PlannerError("auth_error", went=True), "It went, and nothing came of it.",
            "The key was not accepted. Look at it in Settings, under Claude.", "",
        ),
        (
            PlannerError("no_connection"), "It did not go.",
            "The other side could not be reached. This Mac may be offline.", "Show it anew",
        ),
        (
            PlannerError("out_of_time", went=False), "It did not go.",
            "It took longer than Cortex waits.", "Show it anew",
        ),
        (
            PlannerError("not_written_down"), "It did not go.",
            "Cortex can’t write down what goes, so nothing does. The disk may be full.", "",
        ),
        (
            RuntimeError("a private address"), "Cortex can’t tell if it went.",
            "Something went wrong in Cortex itself.", "Show it anew",
        ),
    ],
)  # fmt: skip
async def test_if_nothing_comes_of_it_it_says_whether_it_went(
    world: World, error: Exception, title: str, text: str, again: str
) -> None:
    world.planner.answer = error
    done = await world.sends(await world.shows())
    assert (done.phase, done.title, done.text) == ("failed", title, text)
    assert (done.send, done.again) == ("", again)
    # Whoever wants another one about the same suggestion need not say again what that was.
    another = await world.shows(facts=None)
    assert another.phase == "shown" and "The same error for eight minutes." in another.words


# -- put away --------------------------------------------------------------------


async def test_what_somebody_puts_away_can_no_longer_be_sent(world: World) -> None:
    view = await world.shows()
    await world.asking.close("int_1")
    assert (world.told[-1].phase, world.told[-1].about) == ("gone", "int_1")
    assert world.card.read_about == ["int_1"], "the offer has its usual time again"
    assert (await world.sends(view)).phase == "failed"
    assert world.planner.sent == []
    told = len(world.told)
    await world.asking.close("int_1")
    assert len(world.told) == told, "there is nothing any more"


async def test_whoever_closes_it_before_it_is_there_has_closed_it(world: World) -> None:
    """Both presses are heard in one moment. Otherwise it would come although nobody looks at it."""

    await world.asking.press(RequestAct(act="show"))
    await world.asking.press(RequestAct(act="close"))
    await asyncio.gather(*world.tasks)
    assert [view.phase for view in world.told] == ["gone"]
    assert world.asking.documents() == ()


async def test_a_press_that_comes_too_late_says_so_where_it_was_made(world: World) -> None:
    """The window waits for an answer to its press, and it knows its own place only."""

    view = await world.shows()
    await world.asking.close("int_1")
    told = await world.sends(view)
    assert (told.about, told.phase, told.text) == ("int_1", "failed", "The suggestion is over by now.")
    assert world.told[-1] == told


async def test_what_came_of_it_is_forgotten_once_it_was_seen(world: World) -> None:
    world.planner.answer = PlannerError("busy", went=True)
    await world.sends(await world.shows())
    assert len(world.asking.documents()) == 1 and world.asking.stands_there
    await world.asking.close("int_1")
    assert world.asking.documents() == () and not world.asking.stands_there


async def test_a_pause_takes_everything_away_and_nobody_waits_for_an_answer(world: World) -> None:
    """What has gone goes to its end, because only that says what it costs. Its answer comes to
    nobody."""

    on_the_way = await world.shows()
    world.planner.may_answer.clear()
    sending = asyncio.create_task(world.sends(on_the_way))
    await world.until("sending")
    example = await world.reads_an_example()
    world.asking.forget()
    assert (await sending).phase == "gone"
    assert {(view.about, view.phase) for view in world.told[-2:]} == {
        (THE_EXAMPLE, "gone"), ("int_1", "gone"),
    }  # fmt: skip
    assert (world.planner.left_alone, world.card.answers) == (1, [])
    assert world.asking.documents() == ()
    assert await world.asking.agree(example.id) is None


# -- others who look on -----------------------------------------------------------


async def test_while_others_can_see_the_screen_there_is_not_a_word_of_it(world: World) -> None:
    view = await world.shows()
    world.others_see = True
    world.asking.look_again()
    hidden = world.told[-1]
    assert (hidden.phase, hidden.words, hidden.send, hidden.id) == ("shown", "", "", "")
    assert hidden.title == "Others may see this screen."
    world.asking.look_again()
    assert world.told[-1] is hidden, "nothing is said twice"
    world.others_see = False
    world.asking.look_again()
    assert (world.told[-1].words, world.told[-1].send) == (view.words, "Send it once")


async def test_somebody_who_looks_away_for_a_moment_and_back_reads_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is remembered of them is what the document went by."""

    await world.shows()
    looking = iter([True, True, False])
    monkeypatch.setattr(world.asking, "_watched", lambda: next(looking, True))
    world.asking.look_again()
    world.asking.look_again()
    assert world.told[-1].words == ""


# -- "Go ahead" ---------------------------------------------------------------------


async def test_an_example_never_goes(world: World) -> None:
    view = await world.reads_an_example()
    assert (view.about, view.send) == (THE_EXAMPLE, "Go ahead")
    assert view.words.startswith("The same error for eight minutes.\nreport.py, line 41")
    assert (await world.sends(view)).phase == "failed"
    await world.asking.press(RequestAct(act="send", about="int_1", id=view.id))
    await asyncio.gather(*world.tasks[-1:])
    assert world.planner.sent == []


@pytest.mark.parametrize("code", [False, True])
async def test_go_ahead_is_said_to_the_example_that_stands_there(world: World, code: bool) -> None:
    world.code = code
    view = await world.reads_an_example()
    standing = await world.asking.agree(view.id)
    assert standing is not None
    assert (standing.given_at, standing.code, standing.receiver, standing.days) == (
        world.clock.unix_ms(), code, "Anthropic", 30,
    )  # fmt: skip
    assert world.told[-1].phase == "gone"
    assert await world.asking.agree(view.id) is None, "it is used up"


async def test_go_ahead_covers_what_the_example_showed_and_not_what_was_switched_on_since(
    world: World,
) -> None:
    view = await world.reads_an_example()
    world.code = True
    standing = await world.asking.agree(view.id)
    assert standing is not None and not standing.code


async def test_with_made_up_lines_somebody_has_seen_what_code_would_look_like(world: World) -> None:
    world.code, world.in_sight = True, None
    view = await world.reads_an_example()
    assert "these lines are made up:" in view.words
    standing = await world.asking.agree(view.id)
    assert standing is not None and standing.code


async def test_nobody_can_say_it_to_what_is_not_there_or_is_no_example(world: World) -> None:
    assert await world.asking.agree("") is None
    assert await world.asking.agree("ask_" + "x" * 40) is None
    assert await world.asking.agree((await world.shows()).id) is None
    view = await world.reads_an_example()
    world.others_see = True
    assert await world.asking.agree(view.id) is None, "nobody can read it now"
    world.others_see = False
    world.wait(600)
    assert await world.asking.agree(view.id) is None


async def test_a_request_with_a_secret_can_go_without_it_and_such_an_example_says_it_would_stay(
    world: World,
) -> None:
    world.code = True
    code = f'client = connect("{KEY}")\n' + EDITOR.visible_code
    world.in_sight = EDITOR.model_copy(update={"visible_code": code, "visible_range": (79, 88)})
    shown, example = await world.shows(), await world.reads_an_example()
    assert shown.secret == "One secret was taken out."
    assert example.secret == "There is one secret in it, so a request like this would stay here."
    assert KEY not in shown.words + example.words
    assert (await world.shows(facts=replace(FACTS, file="/another.py"))).secret == ""
