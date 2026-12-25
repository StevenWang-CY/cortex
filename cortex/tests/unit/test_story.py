"""What a person reads on the card follows from the journal, and from nothing else."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from itertools import product
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from countermand.coordinator import State

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.libs.schemas.intervention_transaction import InterventionTransaction
from cortex.libs.schemas.views import SuggestionView
from cortex.services.intervention_engine.manifest import CAPABILITIES, PERMISSION_MS
from cortex.services.presentation.story import (
    KINDS,
    LONGEST,
    Program,
    read_story,
    what_may_stay,
)
from cortex.services.presentation.suggestion import LINGER_MS, Story, tell
from cortex.services.presentation.words import Calendar
from cortex.tests.unit.transaction_desk import BROWSER, EDITOR, MINUTE_MS, Desk, plan

CHROME, CODE = Program(BROWSER[1], BROWSER[0]), Program(EDITOR[1], EDITOR[0])
BOTH = (CHROME, CODE)
BERLIN = Calendar(ZoneInfo("Europe/Berlin"))
LOST = "VS Code could not find parser.py"
DAY_MS = 86_400_000
OFFERED_MS = 5 * MINUTE_MS - PERMISSION_MS
"""An offer ends while there is still time to carry it out."""
CHANGED = "You changed what Cortex may do after this was agreed to."


async def read(desk: Desk, places: tuple[Program, ...] = BOTH, words: bool = True) -> Story:
    return read_story(
        plan() if words else None, await desk.transaction(), places, desk.clock.unix_ms()
    )


async def told(desk: Desk, places: tuple[Program, ...] = BOTH, words: bool = True) -> SuggestionView:
    return tell(await read(desk, places, words), desk.clock.unix_ms(), BERLIN, rev=1)


def card(view: SuggestionView) -> tuple[str, str, str | None]:
    return view.title, view.text, view.main and view.main.label


# -- one after another, as a person sees it -----------------------------------


async def test_an_offer() -> None:
    desk = await Desk.open("docs", "search", "file")
    view = await told(desk)
    assert card(view) == (
        "Look at how split works.", "The same error came up four times.", "Do all three",
    )
    assert [(step.text, step.where, step.state) for step in view.steps] == [
        ("Open the reference", "docs.example.org", "proposed"),
        ("Search for TypeError in split", "Chrome", "proposed"),
        ("Show parser.py, line 88", "VS Code", "proposed"),
    ]
    assert view.manifest_sha256 == desk.manifest.manifest_sha256
    assert view.step_ids == ("docs", "search", "file")
    assert view.ends == desk.clock.unix_ms() + OFFERED_MS


async def test_an_offer_that_needs_a_program_nobody_has_open() -> None:
    desk = await Desk.open("docs", "file")
    for places, note in (
        ((CHROME,), "No editor is connected."),
        ((CODE,), "No browser is connected."),
        ((), "No browser or editor is connected."),
    ):
        view = await told(desk, places)
        assert (view.main, view.note) == (None, note)


async def test_an_offer_nobody_can_take_up_any_more_is_not_shown() -> None:
    desk = await Desk.open("docs")
    desk.wait(OFFERED_MS - 1)
    assert (await told(desk)).phase == "proposed"
    desk.wait(1)
    assert (await told(desk)).phase == "gone"
    assert await desk.refused("docs") == "transaction_closed"


async def test_what_has_no_step_is_not_shown() -> None:
    """Versions before this one gave advice, and may have left some behind."""

    desk = Desk()
    await desk.show(desk.propose("int_1"))
    assert (await told(desk)).phase == "gone"


async def test_while_it_is_being_done() -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    view = await told(desk)
    assert (view.phase, view.note) == ("working", "One moment")
    assert [step.state for step in view.steps] == ["working", "working"]
    await desk.say(command, docs="made")
    assert [step.state for step in (await told(desk)).steps] == ["done", "working"]


async def test_what_was_done_and_until_when_it_can_be_undone() -> None:
    """The time stays true while it passes, so nobody has to be told anew each minute."""

    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    view = await told(desk)
    assert card(view) == ("Done. One tab opened, one file shown.", "Nothing else changed.", "Undo both")
    assert [(step.text, step.where) for step in view.steps] == [
        ("The reference", "docs.example.org"), ("parser.py, line 88", "VS Code"),
    ]
    assert view.ends is not None and view.note == f"until {BERLIN.clock(view.ends)}"
    desk.wait(5 * MINUTE_MS - 1)
    assert (await told(desk)).note == view.note
    desk.wait(1)
    late = await told(desk)
    assert (late.main, late.note) == (None, "")


async def test_only_what_was_changed_is_counted() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="already")
    view = await told(desk)
    assert card(view) == ("Done. One tab opened.", "Nothing else changed.", "Undo")
    assert (view.steps[1].text, view.steps[1].where) == ("parser.py, line 88", "in front already")


@pytest.mark.parametrize(
    ("steps", "title"),
    [(("docs",), "It was there already."), (("docs", "file"), "It was all there already.")],
)
async def test_when_all_of_it_was_so_already(steps: tuple[str, ...], title: str) -> None:
    desk = await Desk.open(*steps)
    await desk.say(await desk.agree(), **dict.fromkeys(steps, "already"))
    view = await told(desk)
    assert card(view) == (title, "", None) and view.steps[0].where == "open already"
    assert view.ends is not None


# -- when something fails -----------------------------------------------------


async def test_a_failure_gives_the_reason() -> None:
    desk = await Desk.open("file")
    await desk.say(await desk.agree(), file=f"failed: {LOST}")
    assert card(await told(desk)) == ("Nothing changed.", f"{LOST}.", None)


async def test_a_failure_beside_something_that_was_so_already_changed_nothing() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="already", file=f"failed: {LOST}")
    assert card(await told(desk)) == ("Nothing changed.", f"{LOST}.", None)


async def test_what_is_agreed_to_together_is_taken_back_together() -> None:
    desk = await Desk.open("docs", "file")
    undo = (await desk.say(await desk.agree(), docs="made", file=f"failed: {LOST}")).undo
    assert undo is not None
    view = await told(desk)
    assert card(view) == ("Taking it back.", f"{LOST}.", None)
    await desk.hand_out(undo)
    await desk.say(undo, docs="undone")
    view = await told(desk)
    assert card(view) == ("Nothing changed.", f"{LOST}, so the rest was taken back.", None)
    assert [(step.text, step.where) for step in view.steps] == [
        ("The reference", "closed again"), ("parser.py, line 88", "didn’t work"),
    ]


async def test_what_somebody_uses_by_then_stays_and_the_card_says_so() -> None:
    desk = await Desk.open("docs", "file")
    undo = (await desk.say(await desk.agree(), docs="made", file=f"failed: {LOST}")).undo
    assert undo is not None
    await desk.hand_out(undo)
    await desk.say(undo, docs="left: You have used this tab since")
    assert card(await told(desk)) == (
        "Not all of it worked.", f"{LOST}. The tab stays, because you have used it since.", None,
    )


async def test_an_approval_that_reached_nobody() -> None:
    desk = await Desk.open("file")
    command = await desk.press("file")
    await desk.coordinator.give_up(command.authorization.authorization_id)
    assert card(await told(desk, (CHROME,))) == ("Nothing changed.", "No editor is connected.", None)
    # Somebody is there again, so who was missing cannot be told any more.
    assert card(await told(desk)) == ("Nothing changed.", "Cortex doesn’t know why.", None)


@pytest.mark.parametrize(
    ("late", "after"),
    [
        ("nothing", "VS Code did not answer in time, so the rest was taken back."),
        ("undone", "VS Code did not answer in time, so it was taken back."),
    ],
)
async def test_a_program_that_does_not_answer(late: str, after: str) -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    await desk.say(command, docs="made")
    undo = await desk.coordinator.give_up(command.authorization.authorization_id)
    assert undo is not None
    view = await told(desk)
    assert card(view) == ("Taking it back.", "VS Code did not answer in time.", None)
    assert [step.state for step in view.steps] == ["done", "unsure"]
    await desk.hand_out(undo)
    await desk.say(undo, docs="undone", file=late)
    assert card(await told(desk)) == ("Nothing changed.", after, None)


async def test_what_goes_with_its_consent_has_not_failed_and_the_card_says_why() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    await desk.ladder.withdraw("open_url")
    [taken] = await desk.coordinator.close_what_is_over()
    assert card(await told(desk)) == ("Taking it back.", CHANGED, None)
    undo = taken.active_restore
    assert undo is not None
    await desk.say(undo, docs="undone", file="stuck: VS Code did not go back")
    assert card(await told(desk)) == (
        "Not everything could be taken back.", f"{CHANGED} VS Code did not go back.", "Try again",
    )
    undo = await desk.undo()
    assert undo is not None and card(await told(desk))[:2] == ("Taking it back.", "One moment."), "they asked"
    await desk.say(undo, file="undone")
    assert card(await told(desk)) == ("Undone.", "Everything is back as it was.", None)


@pytest.mark.parametrize(
    ("docs", "title", "text"),
    [
        ("undone", "Undone.", f"{CHANGED} Everything is back as it was."),
        (
            "left: You have used this tab since", "Nothing was taken back.",
            f"{CHANGED} The tab stays, because you have used it since.",
        ),
    ],
)
async def test_how_it_ended_after_the_consent_was_gone(docs: str, title: str, text: str) -> None:
    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    await desk.ladder.withdraw()
    [taken] = await desk.coordinator.close_what_is_over()
    assert taken.active_restore is not None
    await desk.say(taken.active_restore, docs=docs)
    assert card(await told(desk)) == (title, text, None)


async def test_whoever_wants_it_back_too_still_hears_why_it_was_begun() -> None:
    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    await desk.ladder.withdraw()
    await desk.coordinator.close_what_is_over()
    undo = await desk.undo()
    assert undo is not None and undo.reason == "user_undo"
    assert card(await told(desk)) == ("Taking it back.", CHANGED, None)
    await desk.say(undo, docs="undone")
    assert card(await told(desk)) == ("Undone.", f"{CHANGED} Everything is back as it was.", None)


@pytest.mark.parametrize(
    ("what", "text"),
    [
        ("the consent goes", CHANGED),
        ("Cortex quits", "Cortex was closed before it was done."),
        ("Cortex dies", "Cortex was closed before it was done."),
        ("the person wants it back", "You took it back before it was done."),
        ("nobody answers", "Chrome did not answer in time."),
    ],
)
async def test_what_cut_it_short_is_told(what: str, text: str) -> None:
    desk = await Desk.open("docs")
    await desk.agree()
    if what == "the consent goes":
        await desk.ladder.withdraw()
        await desk.coordinator.close_what_is_over()
    elif what == "Cortex quits":
        await desk.coordinator.stop()
    elif what == "Cortex dies":
        await desk.restart()
    elif what == "the person wants it back":
        await desk.undo()
    else:
        desk.wait(MINUTE_MS)
        await desk.coordinator.close_what_is_over()
    [undo] = await desk.undos()
    # Whoever has just pressed the button knows why.
    now = "One moment." if what == "the person wants it back" else text
    assert card(await told(desk)) == ("Taking it back.", now, None)
    await desk.say(undo, docs="nothing")
    assert card(await told(desk)) == ("Nothing changed.", text, None)


async def _cut_off(how: str, *steps: str) -> tuple[Desk, Any, Any]:
    """Nobody saw the approval through. Returns the command and the undo as well."""

    desk = await Desk.open(*steps)
    command = await desk.agree()
    if how == "Cortex dies":
        await desk.restart()
    else:
        desk.wait(MINUTE_MS)
        await desk.coordinator.close_what_is_over()
    [undo] = await desk.undos()
    return desk, command, undo


CLOSED = "Cortex was closed before it was done."


@pytest.mark.parametrize(
    ("how", "why"),
    [("Cortex dies", CLOSED), ("nobody answers", "Chrome did not answer in time.")],
)
async def test_the_reason_is_still_told_when_everything_is_taken_back(how: str, why: str) -> None:
    """The page was opened, so nothing had failed. The report of it only came too late."""

    desk, command, undo = await _cut_off(how, "docs")
    assert card(await told(desk)) == ("Taking it back.", why, None)
    await desk.say(command, docs="made")
    assert card(await told(desk)) == ("Taking it back.", why, None)
    await desk.say(undo, docs="undone")
    assert card(await told(desk)) == ("Nothing changed.", f"{why[:-1]}, so it was taken back.", None)


@pytest.mark.parametrize(
    ("answer", "title", "text", "press"),
    [
        (
            "left: You have used this tab since", "Nothing was taken back.",
            f"{CLOSED} The tab stays, because you have used it since.", None,
        ),
        (
            "stuck: The browser did not close the tab", "It could not be taken back.",
            f"{CLOSED} The browser did not close the tab.", "Try again",
        ),
    ],
)
async def test_what_stays_after_it_was_cut_off_did_not_fail_either(
    answer: str, title: str, text: str, press: str | None
) -> None:
    desk, command, undo = await _cut_off("Cortex dies", "docs")
    await desk.say(command, docs="made")
    await desk.say(undo, docs=answer)
    assert card(await told(desk)) == (title, text, press)


async def test_everybody_who_did_not_answer_in_time_is_named_once() -> None:
    desk, command, undo = await _cut_off("nobody answers", "docs", "search", "file")
    await desk.say(command, docs="made", search="made", file="made")
    await desk.say(undo, docs="undone", search="undone", file="undone")
    assert (await told(desk)).text == "Chrome and VS Code did not answer in time, so it was taken back."


async def test_who_was_late_is_known_whatever_they_have_said_since() -> None:
    desk, command, _ = await _cut_off("nobody answers", "docs", "file")
    late = "Chrome and VS Code did not answer in time."
    assert card(await told(desk)) == ("Taking it back.", late, None)
    await desk.say(command, file="made")
    assert await desk.undo() is not None
    assert card(await told(desk)) == ("Taking it back.", late, None)


async def test_a_step_that_failed_and_a_program_that_was_silent_are_both_told() -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    await desk.say(command, docs="failed: The browser did not open the page")
    desk.wait(MINUTE_MS)
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.active_restore is not None
    await desk.say(given_up.active_restore, file="undone")
    assert card(await told(desk)) == (
        "Nothing changed.",
        "The browser did not open the page. VS Code did not answer in time, so the rest was taken back.",
        None,
    )


async def test_a_doubt_that_is_cleared_up_leaves_nothing_but_that_it_did_not_work() -> None:
    desk = await Desk.open("docs")
    undo = (await desk.say(await desk.agree(), docs="unsure")).undo
    assert undo is not None
    await desk.say(undo, docs="undone")
    assert card(await told(desk)) == (
        "Nothing changed.", "Not all of it worked, so it was taken back.", None,
    )


# -- taking it back -----------------------------------------------------------


@pytest.mark.parametrize("how", ["undone", "gone"])
async def test_undo(how: str) -> None:
    """Whoever closed the tab first, it is closed."""

    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    undo = await desk.undo()
    assert undo is not None
    view = await told(desk)
    assert card(view) == ("Taking it back.", "One moment.", None)
    assert (view.note, [choice.act for choice in view.asides]) == ("", ["close"])
    await desk.say(undo, docs=how)
    view = await told(desk)
    assert card(view) == ("Undone.", "Everything is back as it was.", None)
    assert view.ends == desk.clock.unix_ms() + LINGER_MS


@pytest.mark.parametrize(
    ("docs", "file", "title", "text"),
    [
        (
            "left: You have used this tab since", "undone", "Undone, except one tab.",
            "You have used it since, so it stays.",
        ),
        (
            "undone", "left: You have worked on it", "Undone, except one file.",
            "You have worked on it, so it stays.",
        ),
        (
            "left: You have used this tab since", "left: You have pinned it",
            "Nothing was taken back.",
            "You have used them since, so they stay.",
        ),
    ],
)
async def test_what_a_person_has_used_since_is_theirs(
    docs: str, file: str, title: str, text: str
) -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs=docs, file=file)
    assert card(await told(desk)) == (title, text, None)


async def test_an_undo_that_did_not_work_can_be_tried_again() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck: The browser did not close the tab", file="stuck")
    view = await told(desk)
    assert view.title == "It could not be taken back."
    await desk.say(undo, file="undone")
    view = await told(desk)
    assert card(view) == (
        "Not everything could be taken back.", "The browser did not close the tab.", "Try again",
    )
    assert view.main is not None and view.main.act == "undo"
    undo = await desk.undo()
    assert undo is not None and (await told(desk)).phase == "undoing"
    await desk.say(undo, docs="undone")
    assert (await told(desk)).title == "Undone."


async def test_what_could_not_be_taken_back_is_told_while_somebody_else_is_away() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, file="stuck: VS Code did not go back")
    assert card(await told(desk, (CODE,))) == (
        "Taking it back.",
        "VS Code did not go back. Chrome isn’t connected. As soon as it is, this is taken back.",
        None,
    )
    await desk.say(undo, docs="undone")
    again = await desk.undo()
    assert again is not None
    assert card(await told(desk)) == ("Taking it back.", "One moment.", None), "that was the time before"


async def test_a_failure_that_cannot_be_taken_back_gives_both_reasons() -> None:
    desk = await Desk.open("docs", "file")
    undo = (await desk.say(await desk.agree(), docs="made", file=f"failed: {LOST}")).undo
    assert undo is not None
    await desk.hand_out(undo)
    await desk.say(undo, docs="stuck: The browser did not close the tab")
    assert card(await told(desk)) == (
        "It could not be taken back.", f"{LOST}. The browser did not close the tab.", "Try again",
    )


async def test_when_nobody_can_tell() -> None:
    desk = await Desk.open("file")
    said = "unsure: VS Code stopped while it was opening parser.py"
    undo = (await desk.say(await desk.agree(), file=said)).undo
    assert undo is not None and (await told(desk)).title == "Taking it back."
    await desk.hand_out(undo)
    await desk.say(undo, file="stuck: VS Code did not go back")
    view = await told(desk)
    assert card(view) == (
        "Cortex can’t tell if it worked.",
        "VS Code stopped while it was opening parser.py. Have a look at parser.py, line 88.",
        "Undo",
    )


async def test_nothing_is_claimed_about_a_step_nobody_has_reported() -> None:
    """Handed out, never heard of, and now it cannot even be looked for."""

    desk = await Desk.open("docs")
    command = await desk.agree()
    undo = await desk.coordinator.give_up(command.authorization.authorization_id)
    assert undo is not None
    lost = desk.receipt(undo, "docs", "stuck: Part of what is here cannot be read", error_code="memory_lost")
    await desk.tell(desk.batch(undo, [lost]))
    assert card(await told(desk))[:2] == (
        "Cortex can’t tell if it worked.",
        "Chrome no longer knows what it has changed. Have a look at the reference.",
    )


async def test_an_old_word_that_comes_late_is_not_a_doubt() -> None:
    """Chrome has lost its memory. Then its first report arrives: nothing was changed. So there
    is nothing to undo, and no button that would do nothing."""

    desk, command, undo = await _cut_off("Cortex dies", "docs")
    lost = desk.receipt(undo, "docs", "stuck: Part of what is here cannot be read", attempt=1, error_code="memory_lost")
    await desk.tell(desk.batch(undo, [lost]))
    assert (await told(desk)).main is not None
    late = desk.receipt(command, "docs", "failed: The browser did not open the page", attempt=1)
    await desk.tell(desk.batch(command, [late]))
    said = ("Nothing changed.", f"The browser did not open the page. {CLOSED}", None)
    assert card(await told(desk)) == said
    assert await desk.undo() is None
    assert (await desk.state(), card(await told(desk))) == ("restored", said)


async def test_an_undo_that_has_to_wait_says_for_whom() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    for places, text in (
        ((CODE,), "Chrome isn’t connected. As soon as it is, this is taken back."),
        ((), "Chrome and VS Code aren’t connected. As soon as they are, this is taken back."),
        (
            (CHROME, Program("editor_2", "vscode")),
            "That VS Code window isn’t connected. As soon as it is, this is taken back.",
        ),
    ):
        view = await told(desk, places)
        assert card(view) == ("Taking it back.", text, None)
        assert (view.note, [choice.act for choice in view.asides]) == ("", ["close"])
    # Whoever has done their part is not waited for.
    await desk.say(undo, docs="undone")
    assert (await told(desk, (CODE,))).text == "One moment."


async def test_a_program_that_is_there_and_silent_is_named_after_a_minute() -> None:
    """It may have been unable to write the command down. The desk asks it again."""

    desk = await Desk.open("docs", "search", "file")
    await desk.say(await desk.agree(), docs="made", search="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    desk.wait(MINUTE_MS - 1)
    assert (await told(desk)).text == "One moment."
    desk.wait(1)
    view = await told(desk)
    assert (view.text, view.note) == (
        "Chrome and VS Code have not answered yet. They are asked again from time to time.", "",
    )
    await desk.say(undo, file="stuck: VS Code did not go back")
    silent = "Chrome has not answered yet. It is asked again from time to time."
    assert (await told(desk)).text == f"VS Code did not go back. {silent}"
    # Whoever is not there cannot answer, and that is the first thing to know.
    assert (await told(desk, (CODE,))).text == (
        "VS Code did not go back. Chrome isn’t connected. As soon as it is, this is taken back."
    )
    desk.wait(6 * DAY_MS)
    assert (await told(desk)).text == f"VS Code did not go back. {silent}"
    # Whoever has just come back is on it, and every press is an undo with a moment of its own.
    just_back = Program(CHROME.id, CHROME.client, since=desk.clock.unix_ms())
    assert (await told(desk, (just_back, CODE))).text == "VS Code did not go back."
    assert await desk.undo() is not None
    assert (await told(desk)).text == "One moment."
    # If the clock was set, nobody can tell how long it has been, and in doubt it is told.
    desk.clock.jump_wall(-DAY_MS)
    assert "have not answered yet" in (await told(desk)).text


async def test_whoever_has_answered_is_not_waited_for_any_more() -> None:
    """VS Code could not do it, and was closed. Nobody asks it again when it is back, so nothing
    depends on that."""

    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, file="stuck: VS Code did not go back")
    view = await told(desk, (CHROME,))
    assert (view.text, view.note) == ("VS Code did not go back.", "")
    assert (await told(desk, ())).text == (
        "VS Code did not go back. Chrome isn’t connected. As soon as it is, this is taken back."
    )


async def test_a_program_that_never_said_who_it_is_is_called_what_it_is() -> None:
    desk = await Desk.open("file")
    command = await desk.agree()
    assert (await told(desk, ())).steps[0].where == "Editor"
    await desk.coordinator.give_up(command.authorization.authorization_id)
    assert (await told(desk, ())).text == (
        "The editor did not answer in time."
        " The editor isn’t connected. As soon as it is, this is taken back."
    )


@pytest.mark.parametrize(
    ("places", "text"),
    [
        ((CODE,), "Chrome has not been back since, so the tab may still be there."),
        (
            (Program("browser_2", "chrome"), CODE),
            "That Chrome window has not been back since, so the tab may still be there.",
        ),
    ],
)
async def test_an_undo_that_nobody_came_back_for(places: tuple[Program, ...], text: str) -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, file="undone")
    desk.wait(7 * DAY_MS)
    await desk.coordinator.close_what_is_over()
    assert card(await told(desk, places)) == ("Not everything could be taken back.", text, None)
    # As soon as it is back there is somebody who can try.
    view = await told(desk)
    assert card(view) == (
        "Not everything could be taken back.",
        "Chrome has not answered since, so the tab may still be there.", "Try again",
    )
    await desk.say(undo, docs="undone")
    assert (await told(desk)).title == "Undone."


async def test_a_step_that_nobody_ever_said_a_word_about() -> None:
    desk = await Desk.open("file")
    await desk.agree()
    desk.wait(MINUTE_MS)
    await desk.coordinator.close_what_is_over()
    assert (await told(desk, ())).title == "Taking it back."
    desk.wait(7 * DAY_MS)
    await desk.coordinator.close_what_is_over()
    assert card(await told(desk, ())) == (
        "Cortex can’t tell if it worked.",
        "The editor has not been back since, so the file may still be there."
        " Have a look at parser.py, line 88.",
        None,
    )


# -- the end of it ------------------------------------------------------------


async def test_a_change_that_is_kept_leaves_the_screen() -> None:
    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()
    assert (await told(desk)).phase == "gone"


async def test_an_offer_that_was_turned_down_leaves_the_screen() -> None:
    desk = await Desk.open("docs")
    await desk.coordinator.abandon("int_1", "not now")
    view = await told(desk)
    assert (view.phase, [step.state for step in view.steps]) == ("gone", ["proposed"])


async def test_a_late_report_does_not_bring_a_finished_card_back() -> None:
    desk = await Desk.open("docs")
    command = await desk.agree()
    await desk.say(command, docs="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="undone")
    before = await told(desk)
    desk.wait(MINUTE_MS)
    late = desk.receipt(command, "docs", "made", attempt=9)
    assert (await desk.tell(desk.batch(command, [late]))).verdict == "accepted"
    assert await told(desk) == before


async def test_after_a_restart_what_happened_can_still_be_told() -> None:
    """The words of the model are gone with the process. The journal is not."""

    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    await desk.restart()
    view = await told(desk, words=False)
    assert card(view) == ("Done. One tab opened.", "Nothing else changed.", "Undo")
    assert view.why == ()


@pytest.mark.parametrize("set_to", [-60 * MINUTE_MS, 6 * MINUTE_MS])
async def test_the_time_on_the_card_is_the_time_that_is_left(set_to: int) -> None:
    """Whatever the clock on the wall says, the press after it is taken and none later."""

    desk = await Desk.open("docs")
    await desk.say(await desk.agree(), docs="made")
    desk.wait(2 * MINUTE_MS)
    desk.clock.jump_wall(set_to)
    view = await told(desk)
    assert view.ends == desk.clock.unix_ms() + 3 * MINUTE_MS
    assert view.note == f"until {BERLIN.clock(view.ends)}"


@pytest.mark.parametrize("waited", [0, 2 * MINUTE_MS])
async def test_a_clock_that_was_set_back_grants_an_offer_no_more_time(waited: int) -> None:
    """The card is there for exactly as long as a press on it is taken."""

    desk = await Desk.open("docs")
    desk.wait(waited)
    desk.clock.jump_wall(-60 * MINUTE_MS)
    left = OFFERED_MS - waited
    assert (await told(desk)).ends == desk.clock.unix_ms() + left
    desk.wait(left)
    assert (await told(desk)).phase == "gone"
    assert await desk.refused("docs") == "transaction_closed"


async def test_an_offer_of_the_last_process_has_no_button() -> None:
    """Nobody has got round to closing it."""

    desk = await Desk.open("docs")
    desk.clock.reboot()
    desk.coordinator = desk._coordinator()
    assert (await told(desk)).phase == "gone"
    assert await desk.refused("docs") == "transaction_closed"


# -- every state, and every mixture -------------------------------------------


async def _proposed(desk: Desk) -> None:
    desk.name = "int_2"
    await desk.coordinator.register_proposal(desk.propose("int_2", "docs", "file"))


async def _delivered(desk: Desk) -> None:
    pass


async def _applying(desk: Desk) -> None:
    await desk.agree()


async def _applied(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made", file="made")


async def _failed(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="failed", file="failed")


async def _restoring(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made", file="failed")


async def _restore_failed(desk: Desk) -> None:
    await _applied(desk)
    await desk.say(await _undo(desk), docs="stuck", file="undone")


async def _restored(desk: Desk) -> None:
    await _applied(desk)
    await desk.say(await _undo(desk), docs="undone", file="undone")


async def _kept(desk: Desk) -> None:
    await _applied(desk)
    await desk.coordinator.put_away(desk.name)


async def _abandoned(desk: Desk) -> None:
    await desk.coordinator.abandon(desk.name, "not now")


async def _undo(desk: Desk) -> Any:
    undo = await desk.undo()
    assert undo is not None
    return undo


REACHED: dict[State, tuple[Callable[[Desk], Awaitable[None]], str]] = {
    State.PROPOSED: (_proposed, "Look at how split works."),
    State.DELIVERED: (_delivered, "Look at how split works."),
    State.APPLYING: (_applying, "Look at how split works."),
    State.APPLIED: (_applied, "Done. One tab opened, one file shown."),
    State.FAILED: (_failed, "Nothing changed."),
    State.RESTORING: (_restoring, "Taking it back."),
    State.RESTORE_FAILED: (_restore_failed, "Not everything could be taken back."),
    State.RESTORED: (_restored, "Undone."),
    State.KEPT: (_kept, "Look at how split works."),
    State.ABANDONED: (_abandoned, "Look at how split works."),
}


async def test_every_state_has_its_words() -> None:
    assert REACHED.keys() == set(State)
    for state, (reach, title) in REACHED.items():
        desk = await Desk.open("docs", "file")
        await reach(desk)
        assert (await desk.transaction()).stage is state
        assert (await told(desk)).title == title, state


def test_rows_of_the_first_version_can_be_told() -> None:
    fixture = Path(__file__).parents[1] / "fixtures" / "transactions_0_6_0.json"
    cards = {}
    for row in json.loads(fixture.read_text("utf-8"))["tables"]["intervention_transactions"]:
        found = InterventionTransaction.model_validate_json(row["aggregate_json"])
        story = read_story(None, found, BOTH, found.updated_at_unix_ms)
        cards[found.intervention_id] = card(tell(story, found.updated_at_unix_ms, BERLIN, rev=1))
    assert cards == {
        "int_applied": ("Done. One tab opened, one file shown.", "Nothing else changed.", None),
        "int_restored": (
            "Nothing changed.", "The file was not found, so the rest was taken back.", None,
        ),
    }


WORDS = ("made", "already", "failed", "unsure", "silent")
WAYS = ("undone", "gone", "left", "nothing", "stuck")


@pytest.mark.parametrize("docs", WORDS)
@pytest.mark.parametrize("file", WORDS)
async def test_no_mixture_of_reports_makes_the_card_say_something_untrue(docs: str, file: str) -> None:
    """Every answer to a command, and every answer to the undo that follows."""

    truth = {"docs": docs, "file": file}
    _, undo, _ = await _until_the_undo(truth)
    steps = [back.action_id for back in undo.actions] if undo else []
    for answers in product(WAYS, repeat=len(steps)):
        desk, undo, asked = await _until_the_undo(truth)
        if undo is not None:
            said = dict(zip(steps, answers, strict=True))
            await desk.say(undo, **said)
            after = {step: f"{truth[step]}, {way}" for step, way in said.items()}
            await _is_true(desk, {**truth, **after}, asked=asked)


async def _until_the_undo(truth: dict[str, str]) -> tuple[Desk, Any, bool]:
    """If none follows by itself, a person asks for one."""

    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    spoken = {step: word for step, word in truth.items() if word != "silent"}
    undo = (await desk.say(command, **spoken)).undo if spoken else None
    if len(spoken) < 2:
        undo = await desk.coordinator.give_up(command.authorization.authorization_id)
    await _is_true(desk, truth, asked=False)
    asked = undo is None
    undo = undo or await desk.coordinator.undo("int_1")
    if undo is not None:
        await desk.hand_out(undo)
        await _is_true(desk, truth, asked=asked)
    return desk, undo, asked


async def _is_true(desk: Desk, truth: dict[str, str], *, asked: bool) -> None:
    """Hold every sentence of the card against what the programs have said."""

    known = await desk.transaction()
    view = await told(desk)
    title, text, said = view.title, view.text, f"{known.state}: {truth}: {view.title} {view.text}"
    there = {step for step, words in truth.items() if words in ("made", "made, stuck")}
    left = {step for step, words in truth.items() if words.endswith("left")}
    # If a change was seen and nobody there remembers it now, it was closed and forgotten.
    back = {
        step for step, words in truth.items()
        if words.endswith((", undone", ", gone")) or words == "made, nothing"
    }
    doubt = {
        step for step, words in truth.items()
        if words in ("unsure", "silent") or (words.endswith("stuck") and not words.startswith("made"))
    }

    assert (title == "Taking it back.") is (known.stage is State.RESTORING), said
    # Only while it is being made is there nothing to press, and that lasts seconds.
    assert view.main or view.asides or known.stage is State.APPLYING, said
    if known.stage is not State.RESTORING:
        if title.startswith("Nothing changed") or title.endswith("there already."):
            assert not (there | left | doubt), said
        if title.endswith("there already."):
            assert set(truth.values()) == {"already"}, said
        if title.startswith("Done."):
            assert there and not (doubt | left | back), said
            assert "failed" not in truth.values(), said
        if "opened" in title or "shown" in title:
            assert ("tab opened" in title, "file shown" in title) == ("docs" in there, "file" in there), said
        if "Everything is back" in text:
            assert back and asked and not (there | left | doubt), said
        if "could not be taken back" in title or "Not everything" in title:
            assert there and not doubt, said
        assert ("can’t tell" in title) is bool(doubt), said
        assert bool(re.search(r"\bstays?\b", text)) is (bool(left) and not (there | doubt)), said
        # The button is there exactly when there is something to take back.
        assert (view.main is not None and view.main.act == "undo") is bool(there | doubt), said
    states = {step.id: step.state for step in view.steps}
    for step, state in states.items():
        if known.stage is State.RESTORING and step not in back | left:
            continue
        assert (state == "yours") is (step in left), said
        assert (state == "undone") is (step in back), said
        assert (state == "unsure") is (step in doubt), said
        assert (state == "done") is (
            step in there or truth[step] in ("already", "already, nothing")
        ), said
    assert "  " not in text and ".." not in text and text == text.strip(), said
    assert text.count("did not answer in time") <= 1, said


# -- names --------------------------------------------------------------------


def test_every_change_there_is_has_words() -> None:
    assert KINDS.keys() == CAPABILITIES.keys()


async def _name(**suggested: Any) -> tuple[str, str]:
    desk = Desk(SuggestedAction(action_id="it", **suggested))
    await desk.show(desk.manifest)
    [step] = (await told(desk)).steps
    return step.text, step.where


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("Open the Python docs", "Open the Python docs"),
        ("open str.split in the Python docs.", "Open str.split in the Python docs"),
        ("Go back to the reference", "Open the reference"),
        ("Read the chapter on clocks", "Open the chapter on clocks"),
        ("Look up str.split", "Open str.split"),
        ("Checkout guide", "Open Checkout guide"),
        ("Python docs: str.split", "Open Python docs: str.split"),
        ("Open", "Open docs.example.org"),
        ("阅读文档", "Open 阅读文档"),
    ],
)
async def test_a_page_is_called_what_the_suggestion_calls_it(label: str, text: str) -> None:
    where = "docs.example.org"
    assert await _name(action_type="open_url", target="https://docs.example.org/x", label=label) == (text, where)


@pytest.mark.parametrize(
    ("address", "where"),
    [
        ("https://docs.example.org/library?q=1", "docs.example.org"),
        ("http://localhost:8080/", "localhost:8080"),
        ("https://docs.python.org@evil.example/", "evil.example"),
        ("https://pаypal.com/", "xn--pypal-4ve.com"),
        ("https://例え.example/", "xn--r8jz45g.example"),
    ],
)
async def test_the_real_site_stands_beside_it(address: str, where: str) -> None:
    """The second-last address has a letter in it that is not the one it looks like."""

    assert (await _name(action_type="open_url", target=address, label="Open your bank"))[1] == where


@pytest.mark.parametrize(
    ("suggested", "expected"),
    [
        (
            {"action_type": "search_error", "label": "Search the error", "target": " TypeError split"},
            ("Search for TypeError split", "Chrome"),
        ),
        (
            {"action_type": "highlight_tab", "label": "Go to the tab with the docs",
             "metadata": {"tab_id": 1, "page": "a" * 16, "tab_title": "Clocks – Notes",
                          "site": "https://docs.example.org"}},
            ("Go to Clocks – Notes", "docs.example.org"),
        ),
        (
            {"action_type": "highlight_tab", "label": "Switch to your notes",
             "metadata": {"tab_id": 1, "page": "a" * 16, "tab_title": "", "site": ""}},
            ("Go to your notes", "Chrome"),
        ),
        (
            {"action_type": "resume_last_active_file", "label": "Back to work", "target": "/a/b/parser.py"},
            ("Show parser.py", "VS Code"),
        ),
        (
            {"action_type": "resume_last_active_file", "label": "Back to work", "target": "/a/x:y.py:7"},
            ("Show x:y.py, line 7", "VS Code"),
        ),
        (
            {"action_type": "open_workspace_file", "label": "Whatever", "metadata": {
                "repository": "example.org/a/b", "path": "src/parser.py", "line": 212}},
            ("Show parser.py, line 212", "VS Code"),
        ),
    ],
)
async def test_what_has_a_name_of_its_own_keeps_it(suggested: Any, expected: tuple[str, str]) -> None:
    assert await _name(**suggested) == expected


async def test_a_name_that_never_ends_is_cut() -> None:
    text, _ = await _name(action_type="open_url", target="https://example.org", label="名" * 200)
    assert text == f"Open {'名' * (LONGEST - 1)}…"


async def test_what_is_searched_for_is_shown_to_the_last_letter() -> None:
    """All of it leaves this Mac."""

    words = "word " * 39 + "last."
    text, _ = await _name(action_type="search_error", target=words, label="Search")
    assert len(words) == 200 > LONGEST
    assert text == f"Search for {words}"


@pytest.mark.parametrize("code", ["interrupted", "cannot_prepare"])
async def test_the_text_of_an_error_is_not_for_people(code: str) -> None:
    desk = await Desk.open("docs")
    command = await desk.agree()
    receipt = desk.receipt(command, "docs", "failed: No tab with id: 7.", error_code=code)
    await desk.tell(desk.batch(command, [receipt]))
    assert (await told(desk)).text == "Chrome was interrupted."


async def test_reasons_are_told_one_by_one() -> None:
    desk = await Desk.open("docs")
    words = plan(
        causal_explanation="The same error in test_parser.py, nine times. You read docs.example.org yesterday!  And v3.11 is out"
    )
    story = read_story(words, await desk.transaction(), BOTH, desk.clock.unix_ms())
    assert story.reasons == (
        "The same error in test_parser.py, nine times.", "You read docs.example.org yesterday!",
        "And v3.11 is out",
    )


# -- what may stay when everything is erased ----------------------------------


async def test_what_may_stay_is_said_without_names() -> None:
    desk = await Desk.open("docs", "search", "file")
    await desk.say(await desk.agree(), docs="made", search="made", file="made")

    async def may_stay() -> tuple[str, ...]:
        return what_may_stay([await desk.transaction()])

    assert await may_stay() == (), "it was accepted, so it stays, and everybody knows"
    undo = await desk.undo()
    assert undo is not None
    assert await may_stay() == (
        "Two tabs in Chrome may stay open.", "One file in VS Code may stay open.",
    )
    await desk.say(undo, docs="undone", search="left", file="stuck")
    assert await may_stay() == ("One file in VS Code may stay open.",)
    again = await desk.undo()
    assert again is not None
    await desk.say(again, file="undone")
    assert await may_stay() == ()


async def test_what_may_stay_of_something_nobody_has_answered_yet() -> None:
    tab = SuggestedAction(
        action_id="tab", action_type="highlight_tab", label="Go to your notes",
        metadata={"tab_id": 1, "page": "a" * 16, "tab_title": "", "site": ""},
    )
    desk = await Desk.open(tab)
    assert what_may_stay([await desk.transaction()]) == ()
    await desk.agree()
    assert what_may_stay([await desk.transaction()]) == (
        "One tab in the browser may stay in front.",
    )
