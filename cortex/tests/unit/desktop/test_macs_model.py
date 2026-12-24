"""What stands on the page "Your Macs", and what becomes of what somebody has begun or pressed."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.settings.linking import (
    GiveKey,
    Help,
    HideCode,
    Leave,
    LetIn,
    MacsPress,
    Rename,
    Share,
    ShowCode,
    SpeakApart,
    StopWaiting,
    Unlink,
    UseCode,
)
from cortex.apps.desktop_shell.views.settings.macs_model import WRONG_KEY, Heard, subject
from cortex.apps.desktop_shell.views.settings.macs_sight import (
    FULL,
    MOST_MACS,
    RELAY,
    begun,
    stand,
    still,
)
from cortex.libs.schemas.views import MacsView
from cortex.link import roster
from cortex.scripts.desktop_scenes import documents
from cortex.services.presentation.macs import SEALED, SHARES
from cortex.tests.support.settings import dialling


def view(name: str, /, **changes: object) -> MacsView:
    return MacsView.model_validate({**documents("macs")[name], **changes})


# -- what stands on the page ------------------------------------------------


@pytest.mark.parametrize(("state", "blocks", "main"), [
    ("alone", {"begin"}, "begin"),
    ("inviting", {"code"}, None),
    ("somebody at the door", {"door"}, "door"),
    ("joining", {"waiting"}, None),
    ("linked", {"begin"}, None),
    ("out of touch", set(), None),
    ("clocks disagree", {"trouble", "begin"}, "trouble"),
    ("another door key", {"trouble"}, "trouble"),
    ("a copy", {"trouble"}, "trouble"),
])
def test_in_every_state_one_thing_at_most_is_the_main_one(state: str, blocks: set[str], main: str | None) -> None:
    standing = stand(view(state), "")
    assert (standing.blocks, standing.main) == (blocks, main)


@pytest.mark.parametrize("state", [name for name, one in documents("macs").items() if one["trouble"]])
def test_a_trouble_is_the_first_line_and_is_said_once(state: str) -> None:
    """Somebody comes to this page because of it."""

    trouble, sight = view(state).trouble, stand(view(state), "")
    assert trouble is not None and (sight.first_line, sight.about) == (trouble.title, trouble.text)
    assert sight.main == "trouble" and "trouble" in sight.blocks, "there is still its button"
    again = stand(view(state), "again")
    assert "trouble" not in again.blocks, "and once somebody has pressed that, nothing is left of it"


def test_while_a_code_is_shown_a_trouble_comes_after_it() -> None:
    away = {"title": "No network.", "text": "Your day goes on.", "act": "retry", "label": "Try now"}
    for state in ("inviting", "joining", "somebody at the door"):
        sight = stand(view(state, trouble=away), "")
        assert sight.first_line == view(state).title and "trouble" in sight.blocks


def test_every_state_of_the_contract_has_words_of_its_own() -> None:
    for name, document in documents("macs").items():
        standing = stand(MacsView.model_validate(document), "")
        assert standing.first_line and standing.first_line[-1] == ".", name


def test_what_somebody_has_begun_comes_before_what_went_wrong() -> None:
    assert stand(view("another door key"), "giving the key").main == "form"
    assert stand(view("a copy"), "again").main == "begin"
    assert stand(view("a copy"), "again").blocks == {"begin"}
    assert stand(view("clocks disagree"), "entering").main == "form"
    # Somebody at the door cannot wait.
    assert stand(view("somebody at the door"), "beginning").main == "door"


def test_there_is_a_main_button_only_while_something_waits_to_be_done() -> None:
    assert stand(view("alone"), "").main == "begin"
    assert stand(view("linked"), "").main is None, "one more is possible, and nothing that waits"
    broken = {"title": "Something from iMac can’t be read.", "text": "It was left out.", "act": None, "label": None}
    assert stand(view("linked", trouble=broken), "").main is None, "there is nothing to press"
    assert stand(view("alone", trouble=broken), "").main == "begin"


def test_when_there_is_no_room_no_button_offers_any() -> None:
    assert MOST_MACS == roster.MAX_MACS and "Eight" in FULL
    mac = documents("macs")["linked"]["macs"][1]
    for count, full in ((MOST_MACS - 1, False), (MOST_MACS, True)):
        crowd = view("linked", macs=[{**mac, "id": str(at)} for at in range(count)])
        sight = stand(crowd, "")
        assert (sight.full, sight.main) == (full, None)
        shown = begun(sight, "")
        assert (shown.ways == (), shown.aside == FULL) == (full, full)
        assert begun(stand(crowd, "again"), "again").ways, "a link that is to be given up can be full"


def test_what_they_share_is_shown_once_somebody_thinks_of_linking() -> None:
    assert not stand(view("alone"), "").sharing
    for name, doing in (("alone", "beginning"), ("alone", "entering"), ("inviting", ""), ("joining", ""), ("linked", "")):
        assert stand(view(name), doing).sharing  # type: ignore[arg-type]


def test_the_relay_is_explained_in_two_sentences() -> None:
    assert RELAY.count(".") == 2 and SEALED in RELAY
    assert SHARES in stand(view("alone"), "").about
    assert SEALED in stand(view("linked"), "").about
    assert SEALED not in stand(view("out of touch"), "").about


def test_whoever_is_at_the_door_is_named() -> None:
    standing = stand(view("somebody at the door"), "")
    assert standing.first_line == "Mac Studio is at the door."
    assert "that it is a Mac Studio with an Apple M2 Max." in standing.about


@pytest.mark.parametrize("state", documents("macs"))
def test_that_cortex_tries_once_more_changes_nothing_until_it_gets_through(state: str) -> None:
    before = view(state)
    for trouble in (before.trouble, None):
        after = still(before, dialling(state, trouble=trouble, speaks_apart=True))
        said = (after.state, after.title, after.detail, after.trouble)
        if before.state == "apart":
            assert said == ("apart", before.title, before.detail, before.trouble) and after.speaks_apart
            assert still(after, dialling(state)).title == before.title, "however often"
        else:
            assert after == dialling(state, trouble=trouble, speaks_apart=True)
        assert still(after, view("linked")) == view("linked")
    assert still(None, dialling(state)) == dialling(state)
    assert still(before, before) == before


def test_while_it_connects_the_page_is_as_when_it_is_connected() -> None:
    dials, linked = stand(dialling("linked"), ""), stand(view("linked"), "")
    assert linked.first_line == "MacBook Pro and Mac Studio are linked."
    assert dials == replace(linked, about=linked.about.replace("They meet at", "Connecting to"))


# -- what somebody has begun ------------------------------------------------


def after(doing: Any, state: str = "alone", **changes: object) -> Heard:
    latest = Heard()
    latest.hear(view(state, **changes))
    latest.begin(doing)
    return latest


@pytest.mark.parametrize(("doing", "state"), [
    ("beginning", "alone"), ("entering", "alone"), ("beginning", "kept back"), ("entering", "a copy"),
    ("giving the key", "another door key"), ("again", "a copy"), ("again", "kept back"),
])
def test_that_the_line_comes_and_goes_ends_nothing(doing: Any, state: str) -> None:
    latest = after(doing, state)
    for document in (dialling(state), view(state), dialling(state, trouble=None), view(state, state="apart", trouble=None), view(state)):
        latest.hear(document)
        assert latest.doing == doing


@pytest.mark.parametrize(("doing", "state", "answer"), [
    ("beginning", "alone", "inviting"), ("beginning", "alone", "somebody at the door"),
    ("beginning", "kept back", "inviting"), ("beginning", "alone", "linked"),
    ("entering", "alone", "joining"), ("entering", "alone", "linked"), ("entering", "a copy", "joining"),
    ("giving the key", "another door key", "linked"), ("giving the key", "another door key", "alone"),
    ("again", "kept back", "linked"), ("again", "a copy", "alone"),
])
def test_the_answer_to_what_was_begun_ends_it(doing: Any, state: str, answer: str) -> None:
    latest = after(doing, state)
    latest.hear(view(answer))
    assert latest.doing == "" and not latest.under_the_trouble


def test_what_is_begun_from_a_trouble_stays_beside_it() -> None:
    latest = after("again", "kept back")
    assert latest.under_the_trouble
    latest.begin("beginning")
    latest.hear(view("linked"))
    assert latest.under_the_trouble and latest.doing == "beginning", "also when the trouble is over"
    latest.begin("")
    assert not latest.under_the_trouble
    assert not after("entering", "alone").under_the_trouble


# -- what was pressed -------------------------------------------------------

STUDIO = documents("macs")["linked"]["macs"][1]
RENAMED = [{**documents("macs")["linked"]["macs"][0], "label": "Kitchen"}, STUDIO]
RETRY = {"title": "No network.", "text": "", "act": "retry", "label": "Try now"}

PRESSES: list[tuple[MacsPress, MacsView, MacsView, MacsView]] = [
    # What is pressed, on which document, one that is about something else, and the one that shows it.
    (Share("day", False), view("linked"), view("both here"), view("linked", shares_day=False)),
    (Share("goals", False), view("linked"), view("linked", shares_day=False), view("linked", shares_goals=False)),
    (Share("workspace", True), view("linked"), view("both here"), view("linked", shares_workspace=True)),
    (SpeakApart(True), view("out of touch"), dialling("out of touch"), view("out of touch, speaking")),
    (Rename("Kitchen"), view("linked"), view("both here"), view("linked", macs=RENAMED)),
    (Unlink("studio"), view("linked"), view("both here"), view("to be unlinked")),
    (Unlink("studio"), view("linked"), view("out of touch"), view("alone")),
    (Leave(), view("linked"), view("out of touch"), view("alone")),
    (LetIn(True), view("somebody at the door"), view("somebody at the door", speaks_apart=True), view("linked")),
    (LetIn(False), view("somebody at the door"), view("somebody at the door", speaks_apart=True), view("inviting")),
    (ShowCode("relay.example.org", "x"), view("alone"), view("alone", speaks_apart=True), view("inviting")),
    (HideCode(), view("inviting"), view("inviting", speaks_apart=True), view("alone")),
    (UseCode("relay.example.org", "x"), view("alone"), view("alone", speaks_apart=True), view("joining")),
    (UseCode("relay.example.org", "x"), view("alone"), view("alone", speaks_apart=True), view("linked")),
    (StopWaiting(), view("joining"), view("joining", speaks_apart=True), view("alone")),
    (GiveKey("x"), view("another door key"), view("another door key", speaks_apart=True), view("linked")),
    (Help("retry"), view("out of touch", trouble=RETRY), view("out of touch", trouble=RETRY, speaks_apart=True), view("linked")),
    (Help("retry"), view("out of touch", trouble=RETRY), dialling("out of touch", trouble=RETRY), view("out of touch", trouble=RETRY)),
]


@pytest.mark.parametrize(("press", "then", "other", "answer"), PRESSES, ids=lambda one: type(one).__name__)
def test_a_press_waits_for_the_document_that_shows_it(press: MacsPress, then: MacsView, other: MacsView, answer: MacsView) -> None:
    latest = Heard()
    latest.hear(then)
    about = latest.press(press)
    assert about == subject(press) and latest.waits_for(about) == press
    latest.hear(other)
    assert latest.waits_for(about) == press, "that one is about something else"
    latest.hear(answer)
    assert latest.waits_for(about) is None


@pytest.mark.parametrize(("press", "then", "other", "answer"), PRESSES, ids=lambda one: type(one).__name__)
def test_the_reason_stays_until_the_document_shows_it_after_all(press: MacsPress, then: MacsView, other: MacsView, answer: MacsView) -> None:
    latest = Heard()
    latest.hear(then)
    about = latest.press(press)
    latest.refuse("No.", press)
    assert latest.waits_for(about) is None and latest.why_not(about) == "No."
    latest.hear(other)
    assert latest.why_not(about) == "No."
    latest.hear(answer)
    assert latest.why_not(about) == ""


def test_each_press_that_is_about_something_else_waits_by_itself() -> None:
    subjects = [subject(press) for press, *_ in PRESSES]
    assert len(set(subjects)) == 12 and subject(Unlink("a")) != subject(Unlink("b"))


def test_what_was_just_chosen_is_expected() -> None:
    latest = Heard()
    assert latest.shown() is None
    latest.hear(view("linked"))
    for press in (Share("goals", False), Share("workspace", True), SpeakApart(True), Rename("Kitchen")):
        latest.press(press)
    latest.hear(view("both here"))
    expected = latest.shown()
    assert expected is not None and latest.view == view("both here")
    assert (expected.shares_day, expected.shares_goals, expected.shares_workspace) == (True, False, True)
    assert expected.speaks_apart and [mac.label for mac in expected.macs] == ["Kitchen", "Mac Studio"]
    latest.refuse("No.")
    assert latest.shown() == view("both here"), "all that waited has come to nothing"
    assert {latest.why_not(about) for about in ("goals", "workspace", "apart", "name")} == {"No."}


def test_the_reason_goes_with_the_next_press_and_with_the_person() -> None:
    latest = Heard()
    latest.hear(view("linked"))
    latest.press(Share("goals", False))
    latest.refuse("No.")
    latest.press(Share("goals", False))
    assert latest.why_not("goals") == ""
    latest.refuse("No.")
    latest.put_away()
    assert latest.why_not("goals") == ""


def test_a_reason_that_comes_late_is_told_all_the_same() -> None:
    latest = Heard()
    latest.hear(view("linked"))
    latest.press(Leave())
    latest.refuse("Cortex has not answered.", Leave())
    latest.refuse("The relay can’t be reached.", Leave())
    assert latest.why_not("leaving") == "The relay can’t be reached."
    latest.refuse("Nothing waits.")
    assert latest.why_not("leaving") == "The relay can’t be reached."


def test_with_cortex_goes_whatever_was_pressed_but_not_what_is_being_typed() -> None:
    latest = after("entering")
    latest.press(Share("goals", False))
    latest.lose()
    assert latest.waits_for("goals") is None and latest.doing == "entering"


def test_a_key_that_the_relay_does_not_take_either_is_said_to_be_wrong() -> None:
    latest = after("giving the key", "another door key")
    latest.press(GiveKey("x"))
    latest.hear(view("another door key", speaks_apart=True))
    assert latest.waits_for("beginning"), "Cortex has not been to the relay yet"
    latest.hear(dialling("another door key", trouble=None))
    latest.hear(view("another door key"))
    assert latest.waits_for("beginning") is None and latest.why_not("beginning") == WRONG_KEY
    assert latest.doing == "giving the key"


def test_an_older_document_says_nothing_about_now() -> None:
    latest = Heard()
    assert latest.hear(view("linked", rev=9)) and not latest.hear(view("out of touch", rev=3))
    assert latest.view == view("linked", rev=9)
    assert latest.hear(view("out of touch", rev=3), anew=True) and latest.view == view("out of touch", rev=3)
