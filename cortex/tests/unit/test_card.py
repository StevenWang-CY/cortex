"""The one place where Cortex says something, from the offer to the last word."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

import pytest
from countermand.coordinator import CLOSED

from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.libs.schemas.views import SuggestionView
from cortex.services.keeping.rows import Page
from cortex.services.llm_engine.facts import Facts
from cortex.services.presentation.request import Fate
from cortex.storage.database import StorageError
from cortex.tests.support.clients import browser
from cortex.tests.unit.suggestion_stage import BERLIN, MINUTE, Stage
from cortex.tests.unit.transaction_desk import plan


@pytest.fixture
def stage() -> Stage:
    return Stage()


def pages(*names: str) -> list[SuggestedAction]:
    return [Page(f"The {name}", f"https://example.com/{name}", "", 40, 0).step for name in names]


# -- the way of a suggestion ------------------------------------------------


async def test_a_suggestion_is_offered_done_and_undone(stage: Stage) -> None:
    assert await stage.offers("docs") is None
    offered = stage.view
    assert (offered.phase, offered.main and offered.main.act) == ("proposed", "do")
    assert stage.browser.told("SUGGESTION_VIEW") == stage.window.told("SUGGESTION_VIEW")

    working = await stage.press("do")
    assert (working.phase, working.main) == ("working", None)
    done = await stage.says(stage.browser, docs="made")
    assert (done.phase, done.main and done.main.act) == ("done", "undo")

    undoing = await stage.press("undo")
    assert undoing.phase == "undoing"
    undone = await stage.says(stage.browser, docs="undone")
    assert undone.phase == "undone"
    assert not stage.card.taken
    assert stage.diary == [("suggested", "Look at how split works"), ("became", "undone")]


async def test_every_document_is_newer_than_the_one_before(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    revs = [payload["rev"] for payload in stage.window.told("SUGGESTION_VIEW")]
    assert revs == sorted(set(revs))


async def test_the_button_is_a_yes_to_exactly_what_it_said(stage: Stage) -> None:
    await stage.offers("docs", "file")
    for wrong in (
        {"manifest_sha256": "0" * 64}, {"manifest_sha256": None}, {"step_ids": ("docs",)},
        {"step_ids": ()}, {"step_ids": ("docs", "file", "more")}, {"id": "int_other"},
    ):  # fmt: skip
        before = stage.view.rev
        view = await stage.press("do", **wrong)  # type: ignore[arg-type]
        assert view.phase == "proposed", wrong
        assert view.rev > before, "the button waits for a new document"
    assert stage.browser.told("INTERVENTION_APPLY") == []
    assert (await stage.press("do")).phase == "working"


async def test_nobody_can_press_twice(stage: Stage) -> None:
    await stage.offers("docs")
    first = stage.view
    await stage.press("do")
    await stage.press(
        "do", id=first.id, manifest_sha256=first.manifest_sha256, step_ids=first.step_ids
    )
    assert len(stage.commands(stage.browser)) == 1


async def test_until_when_it_can_be_undone_is_said_once_and_then_the_change_stays(stage: Stage) -> None:
    """Nothing on the card moves while time goes by."""

    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    ends, notes = stage.view.ends, [stage.view.note]
    for _ in range(12 * 6):
        stage.passes(5_000)
        await stage.desk.coordinator.close_what_is_over()
        await stage.card.look_again()
        if stage.view.note != notes[-1]:
            notes.append(stage.view.note)
    assert ends is not None and notes == [f"until {BERLIN.clock(ends)}", ""]
    assert (stage.view.phase, stage.card.taken) == ("gone", False)
    said = [payload["phase"] for payload in stage.window.told("SUGGESTION_VIEW")]
    assert said.count("done") == 1
    assert stage.diary[-1] == ("became", "kept")


async def test_nothing_new_is_not_said_again(stage: Stage) -> None:
    await stage.offers("docs")
    said = len(stage.window.heard)
    for _ in range(3):
        stage.passes(5_000)
        await stage.card.look_again()
    assert len(stage.window.heard) == said


async def test_an_undo_nobody_answers_makes_room_after_a_while_and_goes_on(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    stage.passes(4 * MINUTE)
    await stage.card.look_again()
    assert stage.view.phase == "undoing"
    stage.passes(MINUTE)
    await stage.card.look_again()
    assert (stage.view.phase, stage.card.taken) == ("gone", False)
    assert await stage.desk.state() == "restoring"
    assert await stage.offers("search") is None


# -- the last words ----------------------------------------------------------


async def _runs_out(stage: Stage) -> None:
    stage.passes(60 * MINUTE)
    await stage.card.tend()


async def _is_turned_down(stage: Stage) -> None:
    await stage.press("not_now")


async def _stays(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.says(stage.editor, file="made")
    stage.passes(5 * MINUTE)
    await stage.card.tend()


async def _is_put_away(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.says(stage.editor, file="made")
    await stage.press("close")
    stage.passes(5 * MINUTE)
    await stage.card.tend()


async def _is_undone(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.says(stage.editor, file="made")
    await stage.press("undo")
    await stage.says(stage.browser, docs="undone")
    await stage.says(stage.editor, file="undone")


async def _is_left_in_part(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.says(stage.editor, file="made")
    await stage.press("undo")
    await stage.says(stage.browser, docs="left: You have scrolled in it")
    await stage.says(stage.editor, file="undone")


async def _does_not_work(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="failed: The page did not open")
    await stage.says(stage.editor, file="failed: The file is gone")


async def _works_in_part(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.says(stage.editor, file="failed: The file is gone")
    await stage.says(stage.browser, docs="undone")


async def _was_so_before(stage: Stage) -> None:
    await stage.press("do")
    await stage.says(stage.browser, docs="already")
    await stage.says(stage.editor, file="already")


async def _is_not_answered_in_time(stage: Stage) -> None:
    await stage.press("do")
    stage.passes(MINUTE)
    await stage.card.tend()
    await stage.says(stage.browser, docs="undone")
    await stage.says(stage.editor, file="nothing")


@pytest.mark.parametrize(
    ("ends", "outcome", "words"),
    [
        (_runs_out, "run_out", ""),
        (_is_turned_down, "turned_down", ""),
        (_stays, "kept", "One tab opened, one file shown."),
        (_is_put_away, "kept", "One tab opened, one file shown."),
        (_is_undone, "undone", "Undone."),
        (_is_left_in_part, "undone", "Undone, except one tab."),
        (_does_not_work, "failed", "Nothing changed. The page did not open. The file is gone."),
        (_works_in_part, "failed", "Nothing changed. The file is gone, so the rest was taken back."),
        (_was_so_before, "kept", "It was all there already."),
        (
            _is_not_answered_in_time, "failed",
            "Nothing changed. Chrome and VS Code did not answer in time, so the rest was taken back.",
        ),
    ],
)  # fmt: skip
async def test_whoever_reads_of_it_later_reads_what_became_of_it(
    stage: Stage, ends: Callable[[Stage], Awaitable[None]], outcome: str, words: str
) -> None:
    await stage.offers("docs", "file")
    await ends(stage)
    assert not stage.card.taken
    ending = stage.endings[-1]
    assert (ending.outcome, ending.over) == (outcome, True)
    assert ending.said == words


async def test_an_end_that_comes_when_the_card_has_gone_is_told_as_well(stage: Stage) -> None:
    """The program that has to take it back was closed. It comes back after a restart."""

    await stage.offers("file")
    await stage.press("do")
    await stage.says(stage.editor, file="made")
    stage.clients.goes(stage.editor)
    await stage.press("undo")
    stage.passes(5 * MINUTE)
    await stage.card.tend()
    assert not stage.card.taken
    [first] = stage.endings
    assert (first.outcome, first.over) == ("undone", False)
    assert first.said.startswith("Taking it back.")
    await stage.desk.restart()
    stage.begin()
    await stage.card.recover()
    stage.clients.comes(stage.editor)
    await stage.messenger.tell(stage.editor, just_connected=True)
    await stage.says(stage.editor, file="undone")
    last = stage.endings[-1]
    assert (last.outcome, last.said, last.over) == (
        "undone", "Undone.", True
    )  # fmt: skip
    assert last.since == first.since


async def test_what_nobody_takes_back_for_a_week_is_told_as_well(stage: Stage) -> None:
    await stage.offers("file")
    await stage.press("do")
    await stage.says(stage.editor, file="made")
    stage.clients.goes(stage.editor)
    await stage.press("undo")
    for minutes in (5, 8 * 24 * 60):
        stage.passes(minutes * MINUTE)
        await stage.card.tend()
    last = stage.endings[-1]
    assert (last.outcome, last.over) == ("undone", True)
    assert last.said.startswith("It could not be taken back.")


# -- others who can see the screen --------------------------------------------


async def test_while_others_see_the_screen_there_is_no_card_and_then_it_is_there_again(
    stage: Stage,
) -> None:
    await stage.offers("docs")
    card, before = stage.view, len(stage.views)
    stage.watched = True
    await stage.card.look_again()
    late = stage.clients.comes(browser("browser_2"))
    await stage.card.greet(late)
    stage.passes(5_000)
    await stage.card.look_again()
    told = [*stage.views[before:], *map(SuggestionView.model_validate, late.told("SUGGESTION_VIEW"))]
    assert {(view.id, view.phase) for view in told} == {(card.id, "gone")}
    for view in told:
        assert (view.title, view.text, view.steps, view.why, view.main) == ("", "", (), (), None)
    assert len(stage.views) == before + 1, "it is not told again and again"
    stage.watched = False
    await stage.card.look_again()
    assert (stage.view.phase, stage.view.title, stage.view.main) == ("proposed", card.title, card.main)


async def test_what_somebody_can_still_take_back_waits_until_the_others_are_gone(
    stage: Stage,
) -> None:
    await stage.offers("docs")
    await stage.press("do")
    stage.watched = True
    assert (await stage.says(stage.browser, docs="made")).phase == "gone"
    stage.passes(2 * MINUTE)
    stage.watched = False
    await stage.card.look_again()
    assert (stage.view.phase, stage.view.main and stage.view.main.act) == ("done", "undo")


async def test_a_last_word_goes_when_others_come(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="failed: Your page is not there")
    farewell = stage.view
    stage.watched = True
    await stage.card.look_again()
    assert (stage.view.id, stage.view.phase, stage.view.text) == (farewell.id, "gone", "")


# -- not wanting it ---------------------------------------------------------


async def test_not_now_puts_it_away_and_asks_for_quiet(stage: Stage) -> None:
    await stage.offers("docs")
    assert (await stage.press("not_now")).phase == "gone"
    assert (stage.quiet_asked_for, stage.card.taken) == (1, False)
    assert stage.diary[-1] == ("became", "turned_down")


async def test_got_it_puts_away_what_goes_on_without_the_card(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    assert (await stage.press("close")).phase == "gone"
    assert (await stage.desk.state(), stage.card.taken) == ("restoring", False)


async def test_got_it_leaves_what_was_done_and_the_time_to_undo_it(stage: Stage) -> None:
    """The press takes the card away and nothing else: the change stays, and whoever withdraws
    their consent in these minutes gets it back all the same."""

    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    assert (await stage.press("close")).phase == "gone"
    assert (await stage.desk.state(), stage.card.taken) == ("applied", False)
    assert stage.remembered == [("adrift", "kept")]
    assert (stage.endings[-1].outcome, stage.endings[-1].over) == (None, False)
    released = stage.browser.told("INTERVENTION_TRANSACTION_STATE")
    await stage.card.tend()
    assert [told["state"] for told in released] == ["applied"], "the browser still remembers it"

    # Nobody shows it to them again, also after a restart.
    await stage.desk.restart()
    stage.begin()
    await stage.card.recover()
    assert (await stage.desk.state(), stage.card.taken) == ("applied", False)

    await stage.desk.ladder.switch("open_url", on=False)
    await stage.card.tend()
    assert await stage.desk.state() == "restoring"
    assert len(stage.undos(stage.browser)) == 1
    assert stage.remembered == [("adrift", "kept")], "it is counted once"


async def test_got_it_is_forgotten_by_the_browser_when_the_time_is_over(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.press("close")
    stage.passes(5 * MINUTE)
    await stage.card.tend()
    assert await stage.desk.state() == "kept"
    assert stage.browser.told("INTERVENTION_TRANSACTION_STATE")[-1]["state"] == "kept"
    assert (stage.endings[-1].outcome, stage.endings[-1].over) == ("kept", True)


# -- while it is being done --------------------------------------------------


async def _is_waited_for(stage: Stage, seconds: float) -> None:
    await stage.offers("docs")
    await stage.press("do")
    stage.passes(round(seconds * 1000))
    await stage.card.tend()


async def test_after_five_seconds_nobody_has_to_wait_any_longer(stage: Stage) -> None:
    await _is_waited_for(stage, 4.9)
    assert (stage.view.phase, stage.view.asides) == ("working", ())
    stage.passes(100)
    await stage.card.tend()
    assert (stage.view.phase, [aside.label for aside in stage.view.asides]) == ("working", ["Got it"])


async def test_a_card_at_work_can_be_put_aside_and_is_there_again_with_undo(stage: Stage) -> None:
    await _is_waited_for(stage, 6)
    assert (await stage.press("close")).phase == "gone"
    stage.passes(4_000)
    await stage.card.tend()
    assert (stage.view.phase, await stage.desk.state()) == ("gone", "applying")
    assert stage.card.taken, "nothing else is said meanwhile"
    done = await stage.says(stage.browser, docs="made")
    assert (done.phase, done.main and done.main.act) == ("done", "undo")
    assert (await stage.press("undo")).phase == "undoing"


async def test_put_aside_it_is_there_again_if_nobody_ever_answers(stage: Stage) -> None:
    await _is_waited_for(stage, 6)
    await stage.press("close")
    for _ in range(12):
        stage.passes(5_000)
        await stage.card.tend()
    assert stage.view.phase == "undoing"
    assert "Chrome did not answer in time." in stage.view.text
    assert stage.endings == [], "it has not come to an end"


async def test_a_disk_that_fails_meanwhile_is_not_asked_a_hundred_times_a_second(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _is_waited_for(stage, 1)
    asked: list[int] = []

    async def fail() -> None:
        asked.append(1)
        raise StorageError("disk I/O error")

    monkeypatch.setattr(stage.desk.coordinator, "close_what_is_over", fail)
    stage.passes(10_000)
    running = asyncio.create_task(stage.card.run())
    await asyncio.sleep(0.1)
    running.cancel()
    assert len(asked) <= 2


async def test_whoever_puts_one_aside_sees_the_next_one(stage: Stage) -> None:
    await _is_waited_for(stage, 6)
    await stage.press("close")
    await stage.says(stage.browser, docs="failed: The page did not open")
    assert (stage.view.phase, stage.card.taken) == ("nothing", False)
    await _is_waited_for(stage, 6)
    assert stage.view.phase == "working"


async def test_not_now_that_comes_after_a_yes_only_tells_the_card_anew(stage: Stage) -> None:
    """The two were pressed in the same moment, perhaps on two screens. It is agreed to by then,
    and somebody who sees it being done has to see it through."""

    await _is_waited_for(stage, 6)
    rev = stage.view.rev
    assert (await stage.press("not_now")).phase == "working"
    assert stage.view.rev > rev
    assert (stage.quiet_asked_for, await stage.desk.state()) == (0, "applying")
    done = await stage.says(stage.browser, docs="made")
    assert (done.phase, (await stage.press("not_now")).phase) == ("done", "done")
    assert (stage.quiet_asked_for, await stage.desk.state()) == (0, "applied")


# -- not wanting to read it --------------------------------------------------


async def test_a_last_word_can_be_put_away(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="failed")
    farewell = stage.view
    assert (farewell.phase, stage.card.taken) == ("nothing", False)
    gone = await stage.press("close")
    assert (gone.phase, gone.id) == ("gone", farewell.id)


async def test_a_press_on_something_old_does_not_hide_what_is_there_now(stage: Stage) -> None:
    await stage.offers("docs")
    old = stage.view
    await stage.press("not_now")
    await stage.offers("search")
    current = stage.view
    shown = await stage.press("close", id=old.id)
    assert (shown.id, shown.phase) == (current.id, "proposed")


async def test_a_pause_takes_an_offer_away_and_leaves_an_undo(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.card.withdraw("paused")
    assert (stage.view.phase, stage.diary[-1]) == ("gone", ("became", "None"))
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.card.withdraw("paused")
    assert stage.view.phase == "done"


async def test_a_pause_is_seen_at_once_and_not_after_the_last_word_before_it(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    undone = await stage.says(stage.browser, docs="undone")
    assert undone.phase == "undone"
    await stage.card.withdraw("paused")
    assert (stage.view.phase, stage.view.id) == ("gone", undone.id)
    told = len(stage.window.heard)
    await stage.card.withdraw("paused")
    assert len(stage.window.heard) == told


async def test_a_last_word_that_has_gone_by_itself_is_not_taken_away_again(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    farewell = await stage.says(stage.browser, docs="failed")
    assert farewell.ends is not None
    stage.passes(farewell.ends - stage.clock.unix_ms())
    told = len(stage.window.heard)
    await stage.card.withdraw("paused")
    assert len(stage.window.heard) == told


# -- another Mac speaks ------------------------------------------------------


async def test_what_nobody_has_touched_goes_when_another_mac_speaks(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.card.step_back()
    assert (stage.view.phase, stage.diary[-1]) == ("gone", ("became", "None"))
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    await stage.card.step_back()
    assert (stage.view.phase, stage.card.taken) == ("gone", False)
    assert stage.remembered == [("adrift", None), ("break", None)], "nobody has turned them down"


async def test_whoever_is_reading_why_is_at_this_mac(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("why")
    stage.passes(MINUTE - 1)
    await stage.card.step_back()
    assert stage.view.phase == "proposed"
    stage.passes(1)
    await stage.card.step_back()
    assert stage.view.phase == "gone"
    # The next one is another card, and nobody has begun to read that.
    await stage.offers("docs")
    await stage.press("why")
    await stage.press("not_now")
    await stage.offers("docs")
    await stage.card.step_back()
    assert stage.view.phase == "gone"


async def test_what_was_agreed_to_stays_whichever_mac_speaks(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.card.step_back()
    assert stage.view.phase == "working"
    await stage.says(stage.browser, docs="made")
    await stage.card.step_back()
    assert stage.view.phase == "done"


# -- whether it can be shown, and done --------------------------------------


async def test_only_one_thing_has_the_place(stage: Stage) -> None:
    await stage.offers("docs")
    assert await stage.offers("search") == "something else has the place"


async def test_what_nobody_could_see_is_not_offered(stage: Stage) -> None:
    stage.clients.there.clear()
    assert await stage.offers("docs") == "nobody could see it"
    assert (stage.card.taken, stage.diary) == (False, [])


async def test_an_objection_in_the_last_moment_leaves_no_offer_behind(stage: Stage) -> None:
    stage.why_not = "it is to be quiet"
    assert await stage.offers("docs") == "it is to be quiet"
    assert (stage.card.taken, stage.window.heard) == (False, [])
    assert await stage.desk.state() == "abandoned"


async def test_a_failure_in_the_last_moment_leaves_no_offer_behind(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fails() -> str | None:
        raise RuntimeError("nobody expected this")

    monkeypatch.setattr(stage, "ask", fails)
    with pytest.raises(RuntimeError):
        await stage.offers("docs")
    assert (stage.card.taken, await stage.desk.state()) == (False, "abandoned")


async def test_without_a_browser_the_card_says_so_and_the_button_comes_with_it(
    stage: Stage,
) -> None:
    stage.clients.goes(stage.browser)
    await stage.offers("docs")
    assert (stage.view.main, stage.view.note) == (None, "No browser is connected.")
    stage.clients.comes(stage.browser)
    await stage.card.look_again()
    assert stage.view.main is not None


async def test_a_card_that_is_only_shown_has_no_button(stage: Stage) -> None:
    stage.only_shown = True
    await stage.offers("docs")
    assert stage.view.main is None
    assert stage.view.note.startswith("Cortex only shows this.")
    stage.only_shown = False
    await stage.card.look_again()
    assert stage.view.main is not None


async def test_a_kind_that_was_switched_off_meanwhile_is_not_done(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.desk.ladder.switch("open_url", on=False)
    view = await stage.press("do")
    assert stage.browser.told("INTERVENTION_APPLY") == []
    assert view.main is None


# -- coming and going -------------------------------------------------------


async def test_whoever_connects_sees_what_everybody_sees(stage: Stage) -> None:
    await stage.offers("docs")
    late = stage.clients.comes(browser("browser_2", "edge"))
    await stage.card.greet(late)
    assert SuggestionView.model_validate(late.told("SUGGESTION_VIEW")[-1]) == stage.view
    await stage.press("not_now")
    later = stage.clients.comes(browser("browser_3"))
    await stage.card.greet(later)
    assert later.told("SUGGESTION_VIEW") == []


async def test_what_was_done_keeps_the_place_across_a_restart(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.desk.restart()
    stage.begin()
    await stage.card.recover()
    view = stage.view
    assert (view.phase, view.main and view.main.act) == ("done", "undo")
    assert (await stage.press("undo")).phase == "undoing"


async def test_an_offer_does_not_outlive_its_process(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.desk.restart()
    stage.begin()
    said = len(stage.window.heard)
    await stage.card.recover()
    assert (stage.card.taken, len(stage.window.heard)) == (False, said)
    assert stage.helpfulness.open == {}


async def test_it_goes_on_by_itself(stage: Stage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cortex.services.suggesting.card.SOON", 0.001)
    await stage.offers("docs")
    running = asyncio.create_task(stage.card.run())
    stage.passes(60 * MINUTE)
    async with asyncio.timeout(1):
        while stage.card.taken:
            await asyncio.sleep(0.001)
    assert (stage.view.phase, stage.diary[-1]) == ("gone", ("became", "run_out"))
    running.cancel()


async def test_what_happens_while_it_looks_is_looked_at_as_well(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[int] = []
    goes_on = asyncio.Event()

    async def tend() -> None:
        looks.append(1)
        await goes_on.wait()

    monkeypatch.setattr(stage.card, "tend", tend)
    running = asyncio.create_task(stage.card.run())
    while not looks:
        await asyncio.sleep(0)
    stage.card.nudge()
    goes_on.set()
    for _ in range(5):
        await asyncio.sleep(0)
    assert len(looks) == 2
    running.cancel()


# -- pages to go on with ----------------------------------------------------


async def test_one_press_on_a_page_opens_exactly_that_page(stage: Stage) -> None:
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    [command] = stage.commands(stage.browser)
    [step] = command.actions
    assert step.parameters["suggested_action"]["target"] == "https://example.com/talk"
    stage.desk.name, stage.desk.manifest = command.manifest.intervention_id, command.manifest
    assert stage.view.phase == "working"
    done = await stage.says(stage.browser, **{step.action_id: "made"})
    assert (done.phase, done.steps[0].text, done.main and done.main.act) == ("done", "The talk", "undo")
    await stage.press("undo")
    assert len(stage.undos(stage.browser)) == 1
    assert stage.diary == [], "it was not a suggestion"


async def test_a_page_that_was_opened_can_be_undone_after_a_restart_too(stage: Stage) -> None:
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    [command] = stage.commands(stage.browser)
    stage.desk.name, stage.desk.manifest = command.manifest.intervention_id, command.manifest
    await stage.says(stage.browser, **{command.actions[0].action_id: "made"})
    await stage.desk.restart()
    stage.begin()
    await stage.card.recover()
    assert (stage.view.phase, stage.view.steps[0].text) == ("done", "The talk")
    assert (await stage.press("undo")).phase == "undoing"
    assert stage.helpfulness.spoken().times == 0, "nobody has suggested it"


async def test_all_pages_together_are_one_press_and_one_undo(stage: Stage) -> None:
    await stage.card.pick_up(pages("talk", "paper"), "a" * 32, stage.window)
    [command] = stage.commands(stage.browser)
    assert [step.parameters["suggested_action"]["label"] for step in command.actions] == [
        "The talk", "The paper",
    ]  # fmt: skip


async def test_the_same_press_twice_opens_a_page_once(stage: Stage) -> None:
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    shown = stage.view
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    assert len(stage.commands(stage.browser)) == 1
    assert stage.view == shown, "and the card is still about the page that was opened"


async def test_what_somebody_asks_for_goes_before_what_cortex_has_to_say(stage: Stage) -> None:
    await stage.offers("docs")
    suggestion = stage.view.id
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    assert stage.view.id != suggestion
    assert stage.diary[-1] == ("became", "None"), "nobody turned it down"


async def test_no_page_is_opened_where_that_is_switched_off(stage: Stage) -> None:
    await stage.desk.ladder.switch("open_url", on=False)
    await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    assert (stage.commands(stage.browser), stage.card.taken) == ([], False)


# -- a disk that is full ----------------------------------------------------

LOOK_THERE = "because Cortex can’t write it down. Look whether the disk is full."


@contextmanager
def full(stage: Stage) -> Iterator[None]:
    """Nothing can be written meanwhile, and what stands there can be read."""

    async def takes_nothing(*_: object, **__: object) -> None:
        raise StorageError("unable to open database file")

    with patch.object(stage.desk.coordinator._store, "commit", takes_nothing):
        yield


async def test_a_press_that_cannot_be_written_down_does_nothing_and_says_so(stage: Stage) -> None:
    """After a crash nobody would know of the change, or that it is gone. The button stays, and works
    once there is room."""

    await stage.offers("docs")
    with full(stage):
        offer = await stage.press("do")
    assert (offer.phase, offer.text) == ("proposed", f"Nothing was done, {LOOK_THERE}")
    assert offer.main is not None and stage.commands(stage.browser) == []
    assert (await stage.press("do")).phase == "working"
    done = await stage.says(stage.browser, docs="made")
    with full(stage):
        still = await stage.press("undo")
    assert (still.phase, still.title, still.main) == ("done", done.title, done.main)
    assert still.text == f"Nothing was taken back, {LOOK_THERE}"
    assert stage.undos(stage.browser) == []
    await stage.card.look_again()
    assert stage.view == still, "it stands there until somebody presses once more"
    assert (await stage.press("undo")).phase == "undoing"
    assert "full" not in (await stage.says(stage.browser, docs="undone")).text


@pytest.mark.parametrize(("act", "quiet"), [("not_now", 1), ("close", 0)])
async def test_whoever_wants_to_see_no_more_of_it_does_not_have_to_make_room_first(
    stage: Stage, act: str, quiet: int
) -> None:
    await stage.offers("docs")
    with full(stage):
        assert (await stage.press(act)).phase == "gone"
        assert (stage.card.taken, stage.quiet_asked_for) == (False, quiet)
    stage.passes(60 * MINUTE)
    await stage.card.tend()
    assert await stage.desk.state() in CLOSED, "and the journal hears of it later"


async def test_what_is_picked_up_is_not_opened_without_a_word(stage: Stage) -> None:
    with full(stage):
        await stage.card.pick_up(pages("talk"), "a" * 32, stage.window)
    assert (stage.view.phase, stage.view.title) == ("nothing", "Nothing was opened.")
    assert "Look whether the disk is full." in stage.view.text and stage.view.ends is not None
    assert (stage.commands(stage.browser), stage.card.taken) == ([], False)
    await stage.card.pick_up(pages("talk"), "b" * 32, stage.window)
    assert stage.view.phase == "working"


async def test_a_full_disk_holds_up_nothing_else_and_is_one_line_in_the_log(
    stage: Stage, caplog: pytest.LogCaptureFixture
) -> None:
    """What is over cannot be closed. The programs are told all the same what is to be undone."""

    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    stage.browser.heard.clear()
    with full(stage):
        stage.passes(8 * 24 * 60 * MINUTE)
        for _ in range(3):
            stage.passes(MINUTE)
            await stage.card.tend()
    assert stage.undos(stage.browser), "it is said again to whoever has not answered"
    assert [(line.levelname, line.exc_info) for line in caplog.records] == [("WARNING", None)]


# -- a break ----------------------------------------------------------------

TWO_HOURS_TEN = 130 * MINUTE


async def test_a_break_is_offered_on_the_same_card(stage: Stage) -> None:
    assert await stage.card.offer_break(TWO_HOURS_TEN, stage.ask) is None
    view = stage.view
    assert (view.phase, view.title, view.text, view.note) == (
        "proposed", "Two hours ten without a break.",
        "Ten minutes, best away from the desk.", "",
    )  # fmt: skip
    assert view.main is not None
    assert [(choice.act, choice.label) for choice in (view.main, *view.asides)] == [
        ("do", "Take ten minutes"), ("breathe", "Breathe for five"), ("not_now", "Not now"),
    ]  # fmt: skip
    assert stage.diary == [("break",)]


@pytest.mark.parametrize(
    ("act", "spent"), [("do", "ten minutes away"), ("breathe", "on the breathing screen")]
)
async def test_a_press_begins_it_and_the_card_goes(stage: Stage, act: str, spent: str) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    assert (await stage.press(act)).phase == "gone"
    await asyncio.sleep(0.01)
    assert (stage.breaks, stage.card.taken, stage.quiet_asked_for) == ([spent], False, 0)
    assert stage.remembered == [("break", "taken_up")]


@pytest.mark.parametrize("act", ["not_now", "close"])
async def test_a_break_that_is_not_wanted_goes(stage: Stage, act: str) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    assert (await stage.press(act)).phase == "gone"
    assert (stage.quiet_asked_for, stage.breaks, stage.card.taken) == (1, ["none"], False)
    assert stage.remembered == [("break", "turned_down")]


async def test_one_that_nobody_takes_goes_after_ten_minutes(stage: Stage) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    stage.passes(10 * MINUTE - 1)
    await stage.card.look_again()
    assert stage.view.phase == "proposed"
    stage.passes(1)
    await stage.card.look_again()
    assert (stage.view.phase, stage.card.taken) == ("gone", False)
    assert stage.remembered == [("break", "run_out")]


async def test_a_clock_that_is_set_back_holds_no_break_on_the_card(stage: Stage) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    stage.clock.jump_wall(-120 * MINUTE)
    stage.passes(10 * MINUTE)
    await stage.card.look_again()
    assert (stage.view.phase, stage.card.taken) == ("gone", False)


async def test_whoever_has_asked_to_be_told_lets_nothing_pass(stage: Stage) -> None:
    for _ in range(5):
        await stage.card.offer_break(TWO_HOURS_TEN, stage.ask, asked_for=True)
        await stage.press("not_now")
    assert stage.helpfulness.may_say("break")
    assert stage.helpfulness.spoken().times == 5, "but it was said"


async def test_a_break_they_have_had_is_not_on_the_card_any_more(stage: Stage) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    await stage.card.rested()
    assert (stage.view.phase, stage.card.taken) == ("gone", False)
    assert stage.remembered == [("break", "taken_up")]
    await stage.offers("docs")
    await stage.card.rested()
    assert stage.view.phase == "proposed", "that has nothing to do with it"


@pytest.mark.parametrize("what", ["a break", "a suggestion"])
async def test_everything_is_written_down_before_anybody_sees_it(
    stage: Stage, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    """Whoever kills Cortex in the moment in which the card comes is not offered the same again."""

    known: list[tuple[int, list[tuple[str, ...]]]] = []

    def say(view: SuggestionView) -> None:
        known.append((len(stage.remembered), list(stage.diary)))

    monkeypatch.setattr(stage.card, "_say", say)
    if what == "a break":
        await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    else:
        await stage.offers("docs")
    assert known[0][0] == 1 and len(known[0][1]) == 1


async def test_a_pause_takes_a_break_away_and_nobody_has_turned_it_down(stage: Stage) -> None:
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    await stage.card.withdraw("paused")
    assert (stage.view.phase, stage.remembered) == ("gone", [("break", None)])


async def test_nothing_is_said_while_the_breathing_screen_is_open(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = asyncio.Event()

    async def breathes() -> Any:
        await closed.wait()

    monkeypatch.setattr(stage.card, "_breathe", breathes)
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    await stage.press("breathe")
    assert stage.card.on_a_break
    assert await stage.offers("docs") == "something else has the place"
    closed.set()
    await asyncio.sleep(0.01)
    assert await stage.offers("docs") is None


async def test_without_the_window_there_is_no_screen_to_open(stage: Stage) -> None:
    stage.clients.goes(stage.window)
    await stage.card.offer_break(TWO_HOURS_TEN, stage.ask)
    view = SuggestionView.model_validate(stage.browser.told("SUGGESTION_VIEW")[-1])
    assert view.main is not None and view.main.act == "do"
    assert [aside.act for aside in view.asides] == ["not_now"]


async def test_breathe_on_a_card_that_is_no_break_does_nothing(stage: Stage) -> None:
    await stage.offers("docs")
    assert (await stage.press("breathe")).phase == "proposed"
    assert (stage.breaks, await stage.desk.state()) == ([], "delivered")


# -- whether somebody has seen it ---------------------------------------------


@pytest.mark.parametrize(
    ("idle", "watched", "seen"),
    [(30.0, False, True), (None, False, False), (700.0, False, False), (30.0, True, False)],
)
async def test_nobody_has_let_pass_what_they_could_not_see(
    stage: Stage, idle: float | None, watched: bool, seen: bool
) -> None:
    """Nobody was there, or somebody else was looking on and so it was not on the screen."""

    for _ in range(3):
        await stage.offers("docs")
        stage.idle, stage.watched = idle, watched
        stage.passes(6 * MINUTE)
        await stage.card.tend()
        assert not stage.card.taken
        stage.idle, stage.watched = 2.0, False
    assert stage.helpfulness.may_say("adrift") is not seen


@pytest.mark.parametrize(
    ("idle", "watched", "over_it", "seen"),
    [
        (500.0, False, True, True), (500.0, False, False, False),
        (None, False, True, False), (500.0, True, True, False),
    ],
    ids=["over the film", "beside the work", "the screen is locked", "others look on"],
)  # fmt: skip
async def test_a_card_over_what_they_watch_was_seen_without_a_touch(
    stage: Stage, idle: float | None, watched: bool, over_it: bool, seen: bool
) -> None:
    for _ in range(3):
        await stage.offers("docs", over_it=over_it)
        stage.idle, stage.watched = idle, watched
        stage.passes(6 * MINUTE)
        await stage.card.tend()
        stage.idle, stage.watched = 2.0, False
    assert stage.helpfulness.may_say("adrift") is not seen


# -- why now ------------------------------------------------------------------


async def test_what_moved_the_moment_is_told_after_the_reasons_and_to_nobody_else(
    stage: Stage,
) -> None:
    await stage.offers("docs", why_now=("Cortex waited six minutes until your hands rested.",))
    assert stage.view.why[-1] == "Cortex waited six minutes until your hands rested."
    current = stage.card.current
    assert current is not None and current.plan is not None
    assert "waited" not in current.plan.causal_explanation
    assert "waited" not in current.manifest.model_dump_json()


async def test_an_undo_that_waits_gives_the_place_back_also_if_the_clock_is_set_back(
    stage: Stage,
) -> None:
    await stage.offers("docs")
    await stage.press("do")
    await stage.says(stage.browser, docs="made")
    stage.clients.goes(stage.browser)
    await stage.press("undo")
    stage.clock.jump_wall(-120 * MINUTE)
    await stage.card.look_again()
    assert stage.card.taken
    stage.passes(5 * MINUTE)
    await stage.card.look_again()
    assert (stage.card.taken, await stage.desk.state()) == (False, "restoring")


# -- "Ask Claude" -----------------------------------------------------------


def acts(view: SuggestionView) -> list[str]:
    return [choice.act for choice in view.asides]


NOTICED = Facts(
    "The same error for eight minutes.", "a.py, line 3: no", "open split in the Python docs",
    "same error", ("It has been there for eight minutes.",),
)  # fmt: skip


async def about(stage: Stage) -> SuggestionView:
    """A rule has said something, and Claude can be asked about it."""

    stage.claude_can_be_asked = True
    await stage.offers("docs", source="rules", facts=NOTICED)
    return stage.view


async def test_claude_can_be_asked_about_what_a_rule_has_said(stage: Stage) -> None:
    offered = await about(stage)
    assert acts(offered) == ["not_now", "ask", "why"]
    assert offered.asides[1].label == "Ask Claude"
    # It is the same on every surface, and depends on whether there is a Claude.
    assert stage.browser.told("SUGGESTION_VIEW") == stage.window.told("SUGGESTION_VIEW")
    stage.claude_can_be_asked = False
    await stage.card.look_again()
    assert acts(stage.view) == ["not_now", "why"]


async def test_where_claude_could_not_know_better_nobody_is_offered_to_ask(stage: Stage) -> None:
    """Of a page that somebody has left, only they and their browser know anything."""

    stage.claude_can_be_asked = True
    await stage.offers("docs", source="rules")
    assert "ask" not in acts(stage.view)
    await stage.press("ask")
    assert stage.asked == []


async def test_nobody_asks_twice_about_the_same(stage: Stage) -> None:
    """Whether the answer is on the card, or there was none that was better."""

    stage.claude_can_be_asked = True
    for source in ("claude", "rules"):
        await stage.offers("docs", source=source, facts=NOTICED, asked="ask_1")
        assert "ask" not in acts(stage.view)
        await stage.press("not_now")


async def test_whoever_reads_a_card_can_see_who_wrote_it(stage: Stage) -> None:
    await stage.offers("docs", source="claude", facts=NOTICED, asked="ask_1")
    by_claude = stage.view
    assert by_claude.text.endswith(" Written by Claude.")
    await stage.press("not_now")
    await stage.offers("docs", source="rules", facts=NOTICED)
    assert by_claude.text == f"{stage.view.text} Written by Claude."


async def test_what_became_of_a_request_is_known_from_the_card(stage: Stage) -> None:
    def fate(name: str) -> Fate | None:
        return stage.helpfulness.fate(name)

    await stage.offers("docs", source="claude", facts=NOTICED, asked="ask_1")
    assert fate("ask_1") == Fate(True, None, open=True)
    await stage.press("do")
    assert fate("ask_1") == Fate(True, "kept", open=True), "at once, and not when it cannot be undone"
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    await stage.says(stage.browser, docs="undone")
    await stage.card.tend()
    assert fate("ask_1") == Fate(True, "undone")
    await stage.offers("docs", source="rules", facts=NOTICED, asked="ask_2")
    await stage.press("not_now")
    assert fate("ask_2") == Fate(False, "turned_down")
    assert fate("ask_3") is None and fate("") is None


async def test_that_press_shows_somebody_what_would_go_and_does_nothing_else(stage: Stage) -> None:
    offered = await about(stage)
    after = await stage.press("ask", on=stage.browser)
    assert stage.asked == [(offered.id, NOTICED)]
    assert (after.phase, after.main, after.manifest_sha256) == (
        "proposed", offered.main, offered.manifest_sha256,
    )  # fmt: skip
    assert after.rev > offered.rev, "the button waits for a new document"
    assert stage.commands(stage.browser) == []


async def test_a_press_that_is_not_offered_any_more_asks_nobody(stage: Stage) -> None:
    offered = await about(stage)
    stage.claude_can_be_asked = False
    assert (await stage.press("ask")).rev > offered.rev
    stage.claude_can_be_asked = True
    await stage.press("ask", id="int_of_yesterday")
    await stage.press("do")
    await stage.press("ask")
    assert stage.asked == []


async def test_the_offer_stays_while_somebody_reads_and_for_its_usual_time_afterwards(
    stage: Stage,
) -> None:
    await about(stage)
    name = stage.view.id
    await stage.press("ask")
    stage.passes(11 * MINUTE)
    await stage.card.tend()
    assert stage.view.phase == "proposed"
    await stage.card.read(name)
    stage.passes(4 * MINUTE)
    await stage.card.tend()
    assert stage.view.phase == "proposed"
    stage.passes(MINUTE)
    await stage.card.tend()
    assert stage.view.phase == "gone"
    await stage.card.read(name)


def from_claude(*steps: str) -> InterventionPlan:
    return plan(*steps, name="int_another", headline="A name hides the function str.")


async def test_the_answer_stands_in_the_place_of_what_the_rule_had_said(stage: Stage) -> None:
    before = await about(stage)
    await stage.press("ask")
    assert await stage.card.answer(before.id, from_claude("search"), "ask_1")
    after = stage.view
    assert (after.id, after.title) == (before.id, "A name hides the function str.")
    assert after.manifest_sha256 != before.manifest_sha256
    assert after.text.endswith("Written by Claude.")
    assert after.why == NOTICED.reasons, "what the rule went by, and nothing about its own step"
    assert stage.helpfulness.fate("ask_1") == Fate(True, None, open=True)
    assert acts(after) == ["not_now", "why"], "it was asked about this one"
    # Whoever still has the old card before them agrees to nothing.
    old = await stage.press("do", manifest_sha256=before.manifest_sha256, step_ids=before.step_ids)
    assert old.phase == "proposed" and stage.commands(stage.browser) == []
    await stage.press("do")
    [command] = stage.commands(stage.browser)
    assert [step.action_id for step in command.actions] == ["search"]
    assert [entry for entry in stage.diary if entry[0] == "suggested"] == [
        ("suggested", "Look at how split works")
    ]


async def test_an_answer_that_comes_after_a_press_changes_nothing(stage: Stage) -> None:
    before = await about(stage)
    await stage.press("ask")
    await stage.press("do")
    assert not await stage.card.answer(before.id, from_claude("search"), "ask_1")
    assert stage.view.title == before.title
    assert not await stage.card.answer("int_of_yesterday", from_claude("search"), "ask_1")


async def test_an_answer_with_nothing_to_press_is_not_for_the_card(stage: Stage) -> None:
    before = await about(stage)
    await stage.desk.ladder.switch("search_error", on=False)
    assert not await stage.card.answer(before.id, from_claude("search"), "ask_1")
    assert stage.view.title == before.title


async def test_nobody_is_asked_about_a_break(stage: Stage) -> None:
    stage.claude_can_be_asked = True
    await stage.card.offer_break(50 * MINUTE, stage.ask)
    assert "ask" not in acts(stage.view)
    await stage.press("ask")
    assert stage.asked == [] and stage.view.phase == "proposed"
