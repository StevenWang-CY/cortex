"""Somebody reads a request before it goes, and sees what comes of it. Nothing goes without that."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine, Mapping
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.ports.spending import MICROS, Verdict
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import CONTEXT_SEND_CONFIRMATION, ContextSourceSelection
from cortex.libs.schemas.views import RequestView
from cortex.services import asking
from cortex.services.asking import Asking
from cortex.services.claude import Claude
from cortex.services.context_engine import Told
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.plan_draft import PlanDraft, draft_to_plan
from cortex.tests.support.claude import AGREED, ANSWER, FACTS, KEY, STEP, WORK

NOTICED = ContextSourceSelection(noticed=True)
FILE = ContextSourceSelection(noticed=True, editor_metadata=True)
ON_THE_CARD = Facts(FACTS.headline, FACTS.summary, FACTS.reasons, "same error")
LOOKS: float = 0.002


class Transport:
    """Would send it."""

    model = "Claude Sonnet 5.6"

    def __init__(self) -> None:
        self.state = "ready"
        self.sent: list[Outbound] = []
        self.answer: Any = ANSWER
        self.may_answer = asyncio.Event()
        self.may_answer.set()
        self.cancelled = 0

    async def write_plan(self, outbound: Outbound, **_: Any) -> InterventionPlan:
        self.sent.append(outbound)
        try:
            await self.may_answer.wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        if isinstance(self.answer, Exception):
            raise self.answer
        return draft_to_plan(PlanDraft.model_validate(self.answer), outbound)

    def reload_credentials(self) -> bool:
        return self.state == "ready"

    def break_off(self) -> None:
        """Nothing here goes unread."""

    async def close(self) -> None:
        """Nothing is on its way."""


class Card:
    """Takes an answer, if the suggestion is still there."""

    def __init__(self) -> None:
        self.takes = True
        self.answers: list[tuple[str, InterventionPlan, Mapping[str, str]]] = []
        self.read_about: list[str] = []

    async def answer(self, name: str, plan: InterventionPlan, hands: Mapping[str, str]) -> bool:
        self.answers.append((name, plan, hands))
        return self.takes

    async def read(self, name: str) -> None:
        self.read_about.append(name)


class World:
    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.transport, self.card = Transport(), Card()
        self.tasks: list[asyncio.Task[object]] = []
        self.told: list[RequestView] = []
        self.context: TaskContext | None = WORK
        self.program_may_answer = asyncio.Event()
        self.program_may_answer.set()
        self.others_see = False
        self.limit: int | None = 20 * MICROS
        config = LLMConfig(privacy=AGREED)
        self.claude = Claude(
            lambda: config, self.clock, None, self.spawn, book=None, ahead=None,  # type: ignore[arg-type]
            build=lambda *_, **__: PrivacyAwarePlanner(config, self.transport, clock=self.clock),
        )  # fmt: skip
        self.claude.choose()
        self.asking = Asking(
            self.clock, self.claude, self, self.card, context=self.look,  # type: ignore[arg-type]
            watched=lambda: self.others_see, say=self.told.append, spawn=self.spawn,
        )  # fmt: skip

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        self.tasks.append(asyncio.create_task(work, name=name))
        return self.tasks[-1]

    def fits(self, micros: int) -> Verdict:
        may = self.limit is None or micros <= self.limit
        return Verdict(may, "" if may else "enough")

    async def look(self) -> Told | None:
        await self.program_may_answer.wait()
        return None if self.context is None else Told(self.context, {"browser": "chrome_1"})

    async def shows(self, kinds: ContextSourceSelection = FILE, **more: Any) -> RequestView:
        return await self.asking.show(kinds, facts=more.pop("facts", ON_THE_CARD), **more)

    async def sends(self, view: RequestView) -> RequestView:
        return await self.asking.send(view.id, CONTEXT_SEND_CONFIRMATION)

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
    assert (view.phase, view.send, view.note) == (
        "shown", "Send it once", "It can cost five cents at most.",
    )  # fmt: skip
    assert view.words.startswith("<NOTICED>\nThe same error for eight minutes.")
    assert "File: parser.py" in view.words and "Rain" not in view.words
    assert [(kind.name, kind.note) for kind in view.kinds] == [
        ("What Cortex noticed", ""), ("Where you are in a file", ""),
    ]  # fmt: skip
    assert view.along == "What Cortex noticed, where you are in a file."
    assert "It would go to Anthropic, and Claude Sonnet 5.6 would read it." in view.text
    assert view.until == world.clock.unix_ms() + 600_000
    assert (world.told, world.transport.sent) == ([view], [])


async def test_whoever_waits_for_a_program_sees_that_something_is_being_done(world: World) -> None:
    world.program_may_answer.clear()
    showing = asyncio.create_task(world.shows(about="int_1"))
    before = await world.until("preparing")
    world.program_may_answer.set()
    view = await showing
    assert (before.title, before.about, view.phase) == ("One moment.", "int_1", "shown")
    assert before.id == view.id and before.rev < view.rev


async def test_for_the_card_what_was_noticed_is_always_among_it_and_never_a_note(world: World) -> None:
    kinds = ContextSourceSelection(user_goal=True, extra_context=True)
    world.asking.about("int_1", ON_THE_CARD, kinds)
    view = await world.until("shown")
    assert view.about == "int_1"
    assert [kind.id for kind in view.kinds] == ["noticed", "user_goal"]


async def test_the_last_one_that_somebody_wants_is_the_one_that_stands_there(world: World) -> None:
    """They change what goes twice while the editor has not answered the first question yet."""

    world.program_may_answer.clear()
    first = asyncio.create_task(world.shows(NOTICED))
    await asyncio.sleep(0.01)
    second = asyncio.create_task(world.shows(FILE))
    await asyncio.sleep(0.01)
    world.program_may_answer.set()
    views = [await first, await second]
    assert [len(view.kinds) for view in views if view.phase == "shown"][-1] == 2
    assert {view.id for view in views} == {world.told[-1].id}
    assert len(world.told[-1].kinds) == 2


async def test_only_the_newest_can_be_sent(world: World) -> None:
    old, new = await world.shows(), await world.shows()
    refused = await world.sends(old)
    assert (refused.phase, refused.title) == ("failed", "It did not go.")
    assert world.transport.sent == []
    assert (await world.sends(new)).phase == "answered"


async def test_both_places_have_one_of_their_own(world: World) -> None:
    """Somebody reads one in Settings, and asks about the card meanwhile."""

    page, card = await world.shows(), await world.shows(about="int_1")
    assert {view.about for view in world.asking.documents()} == {"", "int_1"}
    assert (await world.sends(card)).phase == "gone"
    assert (await world.sends(page)).phase == "answered"


async def test_if_there_is_nothing_to_show_it_says_why(world: World) -> None:
    world.context = None
    view = await world.shows()
    assert (view.phase, view.words, view.send) == ("nothing", "", "")
    assert view.text == "Cortex is paused, so it does not know what is in front of you."
    world.context, world.transport.state = WORK, "credentials_missing"
    view = await world.shows()
    assert (view.text, view.again) == ("Claude needs a key or a sign-in first.", "")
    view = await world.shows(facts=None, about="int_9")
    assert view.text == "The suggestion is over by now."


async def test_what_cortex_itself_gets_wrong_is_said_and_can_be_tried_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def breaks() -> None:
        raise RuntimeError("somebody's words")

    monkeypatch.setattr(world.asking, "_context", breaks)
    view = await world.shows()
    assert (view.phase, view.again) == ("nothing", "Show it anew")
    assert "somebody's words" not in view.text


async def test_what_there_is_nothing_of_is_said_and_with_nothing_chosen_there_is_no_button(
    world: World,
) -> None:
    world.context = WORK.model_copy(update={"goal": "", "browser_context": None})
    chosen = ContextSourceSelection(noticed=True, user_goal=True, browser_metadata=True)
    view = await world.shows(chosen)
    assert view.along == "What Cortex noticed. There is nothing now of your goal, open tabs."
    assert [kind.note for kind in view.kinds] == ["", "There is nothing now", "There is nothing now"]
    nothing = await world.shows(ContextSourceSelection(), facts=None)
    assert (nothing.along, nothing.send, nothing.note) == (
        "Nothing yet.", "", "Choose what may go along.",
    )  # fmt: skip


async def test_without_room_below_the_limit_it_can_be_read_and_not_sent(world: World) -> None:
    world.limit = 1_000
    view = await world.shows()
    assert (view.phase, view.send) == ("shown", "")
    assert view.note == "There is no room for it below your limit for 24 hours."
    world.limit = None
    assert (await world.shows()).send == "Send it once"


# -- time ----------------------------------------------------------------------


async def test_it_says_when_there_is_less_than_a_minute_and_when_it_is_over(world: World) -> None:
    view = await world.shows()
    world.wait(539)
    await asyncio.sleep(10 * LOOKS)
    assert world.told == [view], "nobody is hurried before the last minute"
    for seconds, note in (
        (1, "Less than a minute is left to send it."), (50, "A few seconds are left to send it."),
        (10, "Its time is over. Nothing was sent."),
    ):  # fmt: skip
        world.wait(seconds)
        await _said(world, note)
    last = world.told[-1]
    assert (last.phase, last.send, last.again, last.words) == ("over", "", "Show it anew", view.words)
    assert (await world.sends(view)).text.startswith("Its time was over.")
    assert world.transport.sent == []


async def test_its_time_goes_on_while_the_mac_sleeps(world: World) -> None:
    await world.shows()
    world.clock.sleep(3_600_000)
    await _said(world, "Its time is over. Nothing was sent.")


async def _said(world: World, note: str) -> None:
    async with asyncio.timeout(5):
        while world.told[-1].note != note:
            await asyncio.sleep(LOOKS)


# -- sent ----------------------------------------------------------------------


async def test_what_was_read_goes_and_the_answer_is_on_the_card(world: World) -> None:
    view = await world.shows(about="int_1")
    world.transport.may_answer.clear()
    sending = asyncio.create_task(world.sends(view))
    on_its_way = await world.until("sending")
    assert (on_its_way.words, on_its_way.send) == (view.words, "")
    assert on_its_way.title == "This is on its way to Claude."
    world.transport.may_answer.set()
    done = await sending
    assert [one.words for one in world.transport.sent] == [view.words]
    [(name, plan, hands)] = world.card.answers
    assert (name, plan.headline, hands) == ("int_1", ANSWER["headline"], {"browser": "chrome_1"})
    assert plan.metadata == {"source": "claude", "rule": "same error"}
    assert (done.phase, world.asking.documents()) == ("gone", ())
    # A second press on the same button finds nothing.
    assert (await world.sends(view)).phase == "failed"
    assert len(world.transport.sent) == 1


async def test_a_tab_that_claude_names_is_one_of_those_it_was_shown(world: World) -> None:
    """Whatever has been opened or closed since."""

    tabs = ContextSourceSelection(noticed=True, browser_metadata=True)
    view = await world.shows(tabs, about="int_1")
    world.context = WORK.model_copy(update={"browser_context": None})
    world.transport.answer = {**ANSWER, "step": {**dict.fromkeys(STEP), "kind": "go_to_tab", "tab": 1}}
    await world.sends(view)
    [(_, plan, _)] = world.card.answers
    assert plan.suggested_actions[0].metadata["tab_id"] == 9


async def test_if_the_card_cannot_take_the_answer_it_is_shown_in_words(world: World) -> None:
    world.card.takes = False
    done = await world.sends(await world.shows(about="int_1"))
    assert done.phase == "answered" and done.reply is not None
    assert done.text.startswith("The suggestion it was about is over by now.")
    assert (done.reply.headline, done.reply.where) == (ANSWER["headline"], "docs.python.org")
    assert done.reply.address == STEP["address"]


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
    world.transport.answer = error
    done = await world.sends(await world.shows())
    used_up = "Each request can be sent once, so this one is used up."
    assert (done.phase, done.title, done.text) == ("failed", title, f"{text} {used_up}")
    assert (done.send, done.again) == ("", again)
    # Whoever wants another one about the same suggestion need not say again what that was.
    assert (await world.shows(facts=None)).phase == "shown"


async def test_whoever_wants_another_one_about_the_same_suggestion_gets_that(world: World) -> None:
    world.transport.answer = PlannerError("busy", went=True)
    await world.sends(await world.shows(about="int_1"))
    again = await world.shows(facts=None, about="int_1")
    assert "The same error for eight minutes." in again.words


# -- put away --------------------------------------------------------------------


async def test_what_somebody_puts_away_can_no_longer_be_sent(world: World) -> None:
    view = await world.shows(about="int_1")
    assert (await world.asking.close(view.id)).phase == "gone"
    assert world.told[-1].phase == "gone"
    assert world.card.read_about == ["int_1"], "the offer has its usual time again"
    assert (await world.sends(view)).phase == "failed"
    assert world.transport.sent == []
    assert (await world.asking.close(view.id)).phase == "gone"


async def test_what_came_of_it_is_forgotten_once_it_was_seen(world: World) -> None:
    done = await world.sends(await world.shows())
    assert len(world.asking.documents()) == 1
    await world.asking.close(done.id)
    assert world.asking.documents() == ()


async def test_a_pause_takes_everything_away_and_nobody_waits_for_an_answer(world: World) -> None:
    """What has gone goes to its end, because only that says what it costs. Its answer comes to
    nobody."""

    on_the_way = await world.shows(about="int_1")
    world.transport.may_answer.clear()
    sending = asyncio.create_task(world.sends(on_the_way))
    await world.until("sending")
    page = await world.shows()
    world.asking.forget()
    assert (await sending).phase == "gone"
    assert {(view.about, view.phase) for view in world.told[-2:]} == {("", "gone"), ("int_1", "gone")}
    assert (world.transport.cancelled, world.card.answers, world.asking.documents()) == (1, [], ())
    assert (await world.sends(page)).phase == "failed"


# -- others who look on -----------------------------------------------------------


async def test_while_others_can_see_the_screen_there_is_not_a_word_of_it(world: World) -> None:
    view = await world.shows()
    world.others_see = True
    world.asking.look_again()
    hidden = world.told[-1]
    assert (hidden.phase, hidden.words, hidden.kinds, hidden.send) == ("shown", "", (), "")
    assert hidden.title == "Others may see this screen."
    world.asking.look_again()
    assert world.told[-1] is hidden, "nothing is said twice"
    world.others_see = False
    world.asking.look_again()
    assert (world.told[-1].words, world.told[-1].send) == (view.words, "Send it once")


async def test_an_answer_that_comes_while_others_look_on_waits_until_they_are_gone(
    world: World,
) -> None:
    view = await world.shows()
    world.others_see = True
    assert (await world.sends(view)).reply is None
    world.others_see = False
    world.asking.look_again()
    assert world.told[-1].reply is not None


# -- "Go ahead" ---------------------------------------------------------------------


async def test_an_example_never_goes(world: World) -> None:
    view = await world.shows(NOTICED, example=True, note="a note")
    assert (view.example, view.send, view.note) == (
        True, "Go ahead", "Each can cost five cents at most.",
    )  # fmt: skip
    assert "a note" not in view.words
    assert (await world.sends(view)).phase == "failed"
    assert world.transport.sent == []


async def test_go_ahead_is_said_to_the_example_that_stands_there(world: World) -> None:
    view = await world.shows(FILE, example=True)
    standing = await world.asking.agree(view.id)
    assert standing is not None
    assert (standing.given_at, standing.kinds, standing.receiver) == (
        world.clock.unix_ms(), FILE, "Anthropic",
    )  # fmt: skip
    assert world.told[-1].phase == "gone"
    assert await world.asking.agree(view.id) is None, "it is used up"


async def test_nobody_can_say_it_to_what_is_not_there_or_is_no_example(world: World) -> None:
    assert await world.asking.agree("ctx_" + "x" * 40) is None
    assert await world.asking.agree((await world.shows()).id) is None
    view = await world.shows(example=True)
    world.others_see = True
    assert await world.asking.agree(view.id) is None, "nobody can read it now"
    world.others_see = False
    world.wait(600)
    assert await world.asking.agree(view.id) is None


async def test_if_nothing_is_noticed_the_example_says_what_would_stand_there(world: World) -> None:
    view = await world.shows(NOTICED, example=True, facts=None)
    assert "Here stands what Cortex has noticed, for example: The same error" in view.words


async def test_an_example_with_a_secret_says_that_such_a_one_stays_here(world: World) -> None:
    work = WORK.model_copy(deep=True)
    assert work.editor_context is not None
    work.editor_context.visible_code = f'client = connect("{KEY}")'
    world.context = work
    code = ContextSourceSelection(noticed=True, editor_content=True)
    shown, example = await world.shows(code), await world.shows(code, example=True)
    assert shown.kinds[-1].note == "One secret was taken out"
    assert shown.along == "What Cortex noticed, code and errors. One secret was taken out."
    assert example.kinds[-1].note == (
        "There is one secret in it, so a request like this would stay here"
    )
    assert KEY not in shown.words + example.words
