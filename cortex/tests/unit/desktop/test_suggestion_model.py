"""How it stands with the card, decided without Qt and at any time of the day."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.suggestion.model import (
    NO_ANSWER,
    SPOKEN,
    WHERE_IT_IS,
    Standing,
    news,
    way_out,
)
from cortex.libs.schemas.views import StepView, SuggestionView
from cortex.scripts.desktop_scenes import documents

NOW = 1_797_949_680_000
MINUTE = 60_000
LATER = NOW + 400
"""A button that has just come can be pressed by now."""


def view(name: str, rev: int = 1, **change: Any) -> SuggestionView:
    """A state of the contract, as a later document perhaps."""

    return SuggestionView.model_validate({**documents("suggestion")[name], "rev": rev, **change})


def knowing(name: str, **change: Any) -> Standing:
    standing = Standing()
    assert standing.hear(view(name, **change), NOW)
    return standing


def test_it_needs_no_qt() -> None:
    script = (
        "import sys, cortex.apps.desktop_shell.views.suggestion.model;"
        "assert not [name for name in sys.modules if name.startswith('PySide6')]"
    )
    subprocess.run([sys.executable, "-c", script], check=True, timeout=30)


# -- which document counts --------------------------------------------------


def test_an_older_document_changes_nothing() -> None:
    standing = knowing("done", rev=7)
    assert not standing.hear(view("working", rev=6), NOW)
    assert not standing.hear(view("proposed", rev=5, id="another"), NOW), "whatever it is about"
    assert standing.view is not None and standing.view.phase == "done"


def test_the_same_document_twice_is_one() -> None:
    standing = knowing("proposed", rev=3)
    assert not standing.hear(view("proposed", rev=3), NOW)


def test_what_is_gone_goes_and_nothing_else_does() -> None:
    standing = knowing("proposed", rev=1)
    assert not standing.hear(view("proposed", rev=2, id="another", phase="gone"), NOW)
    assert standing.there(NOW), "that was about another one"
    assert standing.hear(view("proposed", rev=3, phase="gone"), NOW)
    assert not standing.there(NOW)


@pytest.mark.parametrize("before", ["undone", "proposed"])
def test_something_new_takes_its_place(before: str) -> None:
    standing = knowing(before, rev=1)
    standing.put_away()
    assert standing.hear(view("proposed", rev=2, id="another"), NOW)
    assert standing.there(NOW)


def test_after_one_that_is_gone_the_next_one_counts() -> None:
    standing = knowing("proposed", rev=1)
    standing.hear(view("proposed", rev=2, phase="gone"), NOW)
    standing.hear(view("proposed", rev=3, id="another"), NOW)
    assert standing.there(NOW) and standing.may_press("do", LATER)


def test_what_was_gone_while_it_was_being_done_is_there_again_when_it_is_done() -> None:
    """Somebody has put it away on another surface. Cortex takes it off all of them until then."""

    standing = knowing("working", rev=1)
    standing.hear(view("working", rev=2, phase="gone"), NOW)
    assert not standing.there(NOW)
    standing.hear(view("done", rev=3), NOW)
    assert standing.there(NOW) and standing.may_press("undo", LATER)


def test_the_last_word_about_something_nobody_saw_is_not_shown() -> None:
    standing = Standing()
    assert not standing.hear(view("proposed", phase="gone"), NOW)
    assert not standing.there(NOW)


# -- when it is to be seen --------------------------------------------------


def test_it_goes_when_its_time_is_over() -> None:
    standing = knowing("undone", ends=NOW + 10_000)
    assert standing.there(NOW + 9_999) and not standing.over(NOW + 9_999)
    assert not standing.there(NOW + 10_000) and standing.over(NOW + 10_000)


def test_it_does_not_go_from_under_somebody_but_nor_does_it_stay_for_ever() -> None:
    standing, ends = knowing("undone", ends=NOW + 10_000), NOW + 10_000
    assert standing.there(ends, held=True)
    assert standing.there(ends + MINUTE - 1, held=True)
    assert not standing.there(ends + MINUTE, held=True)


def test_a_document_that_comes_too_late_is_not_shown() -> None:
    assert not knowing("undone", ends=NOW).there(NOW)


def test_without_an_end_it_stays() -> None:
    standing = knowing("uncertain")
    assert standing.there(NOW + 10**9) and standing.look_again(NOW) is None


def test_it_is_looked_at_again_when_that_may_be_another_answer() -> None:
    standing = knowing("undone", ends=NOW + 10_000)
    assert standing.look_again(NOW) == 10_000
    assert standing.look_again(NOW + 10_000) == 500, "whether they have gone"


def test_a_long_time_is_measured_in_minutes_because_the_mac_may_sleep() -> None:
    assert knowing("done", ends=NOW + 260_000).look_again(NOW) == MINUTE


def test_saying_twice_that_it_is_gone_does_not_make_it_stay_longer() -> None:
    standing = knowing("proposed", rev=1)
    standing.hear(view("proposed", rev=2, phase="gone"), NOW)
    standing.hear(view("proposed", rev=3, phase="gone"), NOW + MINUTE)
    assert not standing.there(NOW + MINUTE, held=True)


def test_it_can_be_asked_for_while_there_is_something_to_show() -> None:
    standing = knowing("done", rev=1, ends=NOW + 10_000)
    standing.put_away()
    assert standing.can_be_asked_for(NOW + 9_999) and not standing.can_be_asked_for(NOW + 10_000)
    standing.hear(view("done", rev=2, phase="gone"), NOW)
    assert not standing.can_be_asked_for(NOW)
    assert not Standing().can_be_asked_for(NOW)


# -- what the person does ---------------------------------------------------


def test_a_press_names_exactly_what_was_on_the_screen() -> None:
    shown = view("proposed", rev=4)
    standing = Standing()
    standing.hear(shown, NOW)
    act = standing.press("do")
    assert act is not None and (act.id, act.act) == (shown.id, "do")
    assert (act.manifest_sha256, act.step_ids) == (shown.manifest_sha256, shown.step_ids)


def test_the_same_press_has_the_same_name_and_no_other_press_has_it() -> None:
    def named(rev: int, act: Any, id: str = "a") -> str:
        said = knowing("proposed", rev=rev, id=id).press(act)
        assert said is not None
        return said.request_id

    assert named(1, "do") == named(1, "do")
    others = {named(1, "do"), named(2, "do"), named(1, "undo"), named(1, "do", id="b")}
    assert len(others) == 4 and all(len(name) == 32 for name in others)


def test_after_a_press_nothing_is_agreed_to_until_there_is_an_answer() -> None:
    standing = knowing("proposed", rev=1)
    assert standing.may_press("do", LATER)
    standing.press("do")
    assert standing.line(LATER).waits and not standing.may_press("do", LATER)
    assert standing.may_press("why", LATER) and standing.may_press("not_now", LATER)
    standing.hear(view("proposed", rev=2), LATER)
    assert not standing.line(LATER).waits and standing.may_press("do", LATER)


def test_what_is_said_about_something_else_is_no_answer() -> None:
    standing = knowing("proposed", rev=1)
    standing.press("do")
    assert not standing.hear(view("proposed", rev=2, id="another", phase="gone"), LATER)
    assert standing.answer == "awaited"


def test_a_press_that_nobody_answers_can_be_made_again_and_is_the_same_one() -> None:
    standing = knowing("done")
    first = standing.press("undo")
    standing.nobody_answers()
    line = standing.line(LATER)
    assert line.trouble == "Cortex didn’t answer." and line.main is not None and not line.waits
    assert standing.may_press("undo", LATER) and standing.press("undo") == first
    assert standing.line(LATER).trouble == "", "it may still come"


def test_nobody_waits_who_has_not_asked() -> None:
    standing = knowing("done")
    standing.nobody_answers()
    assert standing.line(NOW).trouble == ""


@pytest.mark.parametrize(
    ("name", "act"), [("proposed", "not_now"), ("proposed", "close"), ("a break", "breathe")]
)
def test_a_way_out_waits_for_nobody(name: str, act: Any) -> None:
    """Whoever wants to breathe along gets another window for it, and the card is in its way."""

    standing = knowing(name)
    said = standing.press(act)
    assert said is not None and said.act == act
    assert not standing.there(NOW)


def test_escape_on_a_break_is_not_now_and_begins_nothing() -> None:
    assert way_out(view("a break")) == "not_now"


@pytest.mark.parametrize("answer", ["awaited", "missing"])
def test_whoever_turns_away_from_what_they_agreed_to_has_not_turned_it_down(answer: str) -> None:
    """It is on its way. "Not now" would take away the card with the Undo for it."""

    standing = knowing("proposed", rev=1)
    standing.press("do")
    if answer == "missing":
        standing.nobody_answers()
    assert standing.press("not_now") is None and not standing.there(NOW)
    standing.hear(view("done", rev=2), LATER)
    assert standing.there(LATER) and standing.may_press("undo", LATER + 400)
    said = standing.press("close")
    assert said is not None, "now there is something to let go of"


@pytest.mark.parametrize(
    ("name", "act", "at_work", "outcome"),
    [("proposed", "do", "working", "done"), ("done", "undo", "taking back", "undone")],
)
@pytest.mark.parametrize("way", ["Escape", "a button"])
def test_whoever_turned_away_sees_it_again_when_something_has_come_of_it(
    name: str, act: Any, at_work: str, outcome: str, way: str
) -> None:
    """That it is being done is nothing new to them."""

    standing = knowing(name, rev=1)
    standing.press(act)
    if way == "Escape":
        standing.put_away()
    else:
        standing.press("close")
    standing.hear(view(at_work, rev=2), LATER)
    assert not standing.there(LATER) and standing.can_be_asked_for(LATER)
    standing.hear(view(outcome, rev=3), LATER)
    assert standing.there(LATER)


# -- asking Claude ------------------------------------------------------------


def test_whoever_asks_claude_has_agreed_to_nothing_and_can_still_turn_it_down() -> None:
    """The next document says that Cortex has heard it. "Not now" before that is "not now"."""

    standing = knowing("Claude can be asked", rev=1)
    asked = standing.press("ask")
    assert asked is not None and asked.act == "ask" and standing.line(LATER).waits
    assert not standing.may_press("ask", LATER) and not standing.may_press("do", LATER)
    said = standing.press("not_now")
    assert said is not None and said.act == "not_now" and not standing.there(LATER)


def test_while_somebody_reads_about_it_elsewhere_the_card_is_not_in_the_way() -> None:
    standing = knowing("Claude can be asked", rev=1)
    standing.press("ask")
    standing.hear(view("Claude can be asked", rev=2), LATER)
    assert standing.there(LATER) and standing.may_press("ask", LATER)
    standing.step_aside(view("Claude can be asked").id)
    assert not standing.there(LATER) and standing.can_be_asked_for(LATER)
    standing.hear(view("Claude can be asked", rev=3, title="What Claude has written."), LATER)
    assert not standing.there(LATER), "until that window is gone"
    standing.step_aside("")
    assert standing.there(LATER)


def test_a_window_about_an_older_one_hides_no_other_suggestion() -> None:
    standing = knowing("Claude can be asked", rev=1)
    standing.step_aside(view("Claude can be asked").id)
    standing.hear(view("proposed", rev=2, id="another"), NOW)
    assert standing.there(NOW)


def test_whoever_asks_for_the_card_meanwhile_gets_it() -> None:
    standing = knowing("Claude can be asked", rev=1)
    standing.step_aside(view("Claude can be asked").id)
    standing.ask_for()
    assert standing.there(NOW)


# -- after that ---------------------------------------------------------------


def test_whoever_was_there_when_it_began_sees_it_through() -> None:
    standing = knowing("proposed", rev=1)
    standing.put_away()
    standing.ask_for()
    standing.press("do")
    standing.hear(view("working", rev=2), LATER)
    assert standing.there(LATER)


def test_what_was_put_away_comes_back_only_with_something_else_to_say() -> None:
    standing = knowing("done", rev=1)
    standing.put_away()
    standing.hear(view("done", rev=2, note="for three more minutes"), NOW)
    assert not standing.there(NOW), "that the minutes run is nothing new"
    standing.hear(view("uncertain", rev=3), NOW)
    assert standing.there(NOW)


def test_what_was_put_away_can_be_asked_for() -> None:
    standing = knowing("done")
    standing.put_away()
    standing.ask_for()
    assert standing.there(NOW)


def test_nobody_can_agree_when_the_time_is_over() -> None:
    standing = knowing("done", ends=NOW + 1_000)
    assert standing.may_press("undo", NOW + 999)
    assert not standing.may_press("undo", NOW + 1_000)
    assert standing.may_press("close", NOW + 1_000)


def test_the_answer_to_a_press_is_not_missed_because_the_time_was_over_meanwhile() -> None:
    standing = knowing("done", rev=1, ends=NOW + 500)
    standing.press("undo")
    assert standing.there(NOW + 600) and standing.can_be_asked_for(NOW + 600), "it waits for the answer"
    standing.nobody_answers()
    assert not standing.there(NOW + 5_000)


@pytest.mark.parametrize("answer", ["awaited", "missing"])
def test_what_a_press_has_ended_goes_at_once_also_from_under_the_pointer(answer: str) -> None:
    """The pointer is on the button that was pressed. Agreeing to a break opens another window."""

    standing = knowing("proposed", rev=1)
    standing.press("do")
    if answer == "missing":
        standing.nobody_answers()
    standing.hear(view("proposed", rev=2, phase="gone"), NOW)
    assert not standing.there(NOW, held=True)


def test_there_has_to_be_something_to_press() -> None:
    with pytest.raises(ValueError, match="nothing to press"):
        Standing().press("do")


# -- the last line ----------------------------------------------------------


@pytest.mark.parametrize("name", ["proposed", "cannot act", "working", "done", "undone"])
def test_the_last_line_offers_what_the_document_offers(name: str) -> None:
    line, told = knowing(name).line(NOW), view(name)
    assert (line.main, line.note, line.asides) == (told.main, told.note, told.asides)
    assert not (line.waits or line.over or line.trouble)


@pytest.mark.parametrize(
    ("name", "said"), [("proposed", "It is over."), ("done", "Too late to undo.")]
)
def test_a_button_that_nobody_can_press_any_more_gives_way_to_a_word(name: str, said: str) -> None:
    standing = knowing(name, ends=NOW + 1_000)
    line = standing.line(NOW + 1_000)
    assert (line.main, line.note, line.over) == (None, said, True)
    assert line.asides == view(name).asides


def test_where_no_button_was_there_is_nothing_to_say_about_it() -> None:
    assert knowing("undone", ends=NOW).line(NOW).note == ""
    assert knowing("cannot act", ends=NOW).line(NOW).note == "Chrome isn’t connected."


def test_while_an_answer_is_awaited_the_button_stays_also_when_the_time_is_over() -> None:
    standing = knowing("done", ends=NOW + 500)
    standing.press("undo")
    line = standing.line(NOW + 600)
    assert line.main is not None and line.waits and not line.over
    standing.nobody_answers()
    line = standing.line(NOW + 5_000)
    assert (line.main, line.over, line.trouble) == (None, True, NO_ANSWER)


# -- a button that has just come --------------------------------------------


def test_a_button_that_has_just_come_cannot_be_pressed() -> None:
    standing = knowing("proposed", rev=1)
    assert not standing.may_press("do", NOW) and not standing.may_press("not_now", NOW + 399)
    assert standing.may_press("do", NOW + 400)
    standing.hear(view("done", rev=2), LATER)
    assert not standing.may_press("undo", LATER + 150), "Return, pressed twice"
    assert standing.may_press("undo", LATER + 400)


def test_a_button_that_stays_what_it_was_can_be_pressed_all_the_time() -> None:
    standing = knowing("done", rev=1)
    standing.hear(view("done", rev=2, note="for three more minutes"), LATER)
    assert standing.may_press("undo", LATER)


def test_the_same_words_about_something_else_are_another_button() -> None:
    standing = knowing("undone", rev=1)
    standing.hear(view("undone", rev=2, id="another"), LATER)
    assert not standing.may_press("close", LATER)


def test_a_card_that_comes_by_itself_may_come_under_a_click() -> None:
    standing = knowing("proposed")
    standing.arrive(LATER)
    assert not standing.may_press("do", LATER)


def test_a_clock_that_is_set_back_does_not_lock_the_buttons() -> None:
    assert knowing("proposed").may_press("do", NOW - 3_600_000)


def test_nor_does_it_bring_back_what_is_gone() -> None:
    standing = knowing("proposed", rev=1)
    standing.hear(view("proposed", rev=2, phase="gone"), NOW)
    assert standing.over(NOW - 3_600_000) and not standing.there(NOW - 3_600_000)


# -- words ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "act"),
    [("proposed", "not_now"), ("undone", "close"), ("uncertain", "close"), ("done", None), ("working", None)],
)
def test_escape_stands_for_the_way_out_of_the_document(name: str, act: str | None) -> None:
    assert way_out(view(name)) == act


def test_there_is_no_way_out_of_nothing() -> None:
    assert way_out(None) is None


def test_what_becomes_of_a_step_is_said_once() -> None:
    """The document has words for it, and where it still names the place, the card has one."""

    states = StepView.model_fields["state"].annotation.__args__  # type: ignore[union-attr]
    steps = [step for name in documents("suggestion") for step in view(name).steps]
    names_its_place = {step.state for step in steps if step.where == "VS Code"}
    assert {step.state for step in steps} == set(states)
    assert names_its_place == {"proposed", *SPOKEN}


class Listener:
    """Hears what is new, step by step."""

    def __init__(self) -> None:
        self.standing = Standing()
        self.before: Any = None

    def hears(self, now: int = NOW) -> str:
        assert self.standing.view is not None
        seen = (self.standing.view, self.standing.line(now))
        said, self.before = news(self.before, seen), seen
        return said

    def after(self, name: str, **change: Any) -> str:
        last = self.standing.view
        assert self.standing.hear(view(name, rev=last.rev + 1 if last else 1, **change), NOW)
        return self.hears()


def test_those_who_listen_hear_what_is_new() -> None:
    listener, proposed = Listener(), view("proposed")
    assert listener.after("proposed") == (
        f"{proposed.title} Cortex can open re.match in the Python docs, docs.python.org. {WHERE_IT_IS}"
    )
    same = {"title": proposed.title, "text": proposed.text}
    assert listener.after("working", **same) == "One moment"
    assert listener.after("done") == "Done. One tab opened, one file shown. Nothing else changed."
    assert listener.after("done", note="for three more minutes") == ""
    assert listener.after("proposed", id="another").endswith(WHERE_IT_IS)


def test_a_button_that_goes_or_cannot_be_there_has_a_reason() -> None:
    listener = Listener()
    listener.after("proposed")
    assert listener.after("cannot act") == "Chrome isn’t connected."
    assert listener.after("proposed") == "", "it is there again, and the keyboard with it"
    first = Listener().after("cannot act")
    assert first.endswith(f"Chrome isn’t connected. {WHERE_IT_IS}") and "Cortex can" not in first
    assert Listener().after("working") == "Going on where you left off. One moment", "no text, no loose space"


def test_what_the_card_knows_better_than_the_document_is_heard_once() -> None:
    listener = Listener()
    listener.after("done", ends=NOW + 9_000)
    listener.standing.press("undo")
    assert listener.hears() == "", "they have pressed it themselves"
    listener.standing.nobody_answers()
    assert [listener.hears(), listener.hears()] == ["Cortex didn’t answer.", ""]
    listener.standing.press("undo")
    assert listener.hears() == ""
    listener.standing.nobody_answers()
    assert listener.hears() == NO_ANSWER, "this time neither"
    listener.standing.press("undo")
    listener.hears()
    listener.standing.nobody_answers()
    assert listener.hears(NOW + 9_000) == "Cortex didn’t answer. Too late to undo."
    listener = Listener()
    listener.after("proposed", ends=NOW + 9_000)
    assert [listener.hears(NOW + 9_000), listener.hears(NOW + 9_500)] == ["It is over.", ""]
