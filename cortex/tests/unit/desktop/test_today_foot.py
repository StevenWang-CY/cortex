"""The last line of Today: pausing, resuming, ending the day, starting and quitting."""

from __future__ import annotations

from typing import get_args

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.now import STARTING, STOPPING, Away, Kind
from cortex.apps.desktop_shell.views.remedies import SAYS
from cortex.libs.schemas.views import DayView, PauseAct
from cortex.scripts.desktop_scenes import STOPPED, after
from cortex.tests.support.desktop import chain, picture, pixels, place, pump, spoken, until
from cortex.tests.support.today import Host, click, day, opened, place_of

PAUSED, ENDED = day("paused"), day("day ended")
RESUME, END, UNTIL_I_SAY = PauseAct(kind="resume"), PauseAct(kind="day"), PauseAct(kind="pause")
ANSWERS = [
    ("15 min", PauseAct(kind="pause", minutes=15)), ("1 hour", PauseAct(kind="pause", minutes=60)),
    ("Until I say", UNTIL_I_SAY),
]


@pytest.fixture
def host() -> Host:
    return opened()


def buttons(host: Host) -> list[str]:
    """What there is to press, line by line, from left to right."""

    def at(one: Button) -> tuple[int, int]:
        corner = one.mapTo(host.window, QPoint(0, 0))
        return corner.y(), corner.x()

    return [one.words for one in sorted(host.page.foot.findChildren(Button), key=at) if one.isVisible()]


def presses(host: Host) -> list[tuple[str, object]]:
    return [said for said in host.said if said[0] != "still"]


def is_filled(button: Button) -> bool:
    return bool(pixels(picture(button), DAY.ink)) and button.kind == "main"


def hit(key: Qt.Key) -> None:
    """Whatever has the keyboard at this moment."""

    here = QApplication.focusWidget()
    assert here is not None
    QTest.keyClick(here, key)
    pump()


def answers_at_once(host: Host) -> None:
    """Cortex does, mostly within a few milliseconds."""

    def answer(act: PauseAct) -> None:
        state = {"resume": "two Macs", "pause": "paused", "day": "day ended"}[act.kind]
        host.tells(day(state, rev=host.page._heard._rev + 1))

    host.page.paused.connect(answer)


# -- what Cortex keeps to itself ---------------------------------------------


def test_whoever_has_asked_for_quiet_can_end_it_beside_the_words_that_say_so(host: Host) -> None:
    host.tells(day("quiet", rev=2))
    assert buttons(host) == ["Speak again", "Pause", "End the day"]
    words, press = place(host.page.foot.quiet, host.window), place(host.page.foot.speak, host.window)
    assert host.page.foot.quiet.text() == "No suggestions until 15:45."
    assert 0 < press.left() - words.right() < 40 and abs(press.center().y() - words.center().y()) <= 2
    click(host.button("Speak again"))
    assert presses(host) == [("paused", PauseAct(kind="resume"))]
    assert host.page.foot.speak.busy and host.page.foot.pause.button.busy
    host.tells(day(rev=3))
    assert buttons(host) == ["Pause", "End the day"] and not host.page.foot.pause.button.busy


def test_what_ends_by_itself_is_only_said(host: Host) -> None:
    """The quiet hours of a week, and another Mac that cannot be asked."""

    host.tells(day("a quiet hour", rev=2))
    assert host.page.foot.quiet.text() == "No suggestions until 16:00." and not host.page.foot.speak.isVisible()


def test_nobody_answers_to_speak_again(host: Host) -> None:
    host.tells(day("quiet", rev=2))
    click(host.button("Speak again"))
    host.waits_in_vain()
    assert host.page.foot.said.text() == "Cortex didn’t answer. It is still quiet."
    assert "No suggestions until 15:45." in host.words() and not host.page.foot.speak.busy


# -- nobody who could tell it anything ----------------------------------------


def test_while_nothing_was_ever_connected_it_says_so_and_leads_there(host: Host) -> None:
    asked: list[str] = []
    host.page.company_wanted.connect(lambda: asked.append("there"))
    host.page.apply_alone(True)
    assert host.page.foot.quiet.text() == "No suggestions yet."
    assert buttons(host) == ["Connect a browser or editor", "Pause", "End the day"]
    click(host.button("Connect a browser or editor"))
    assert asked == ["there"] and presses(host) == [], "that changes nothing about the day"
    host.page.apply_alone(False)
    assert host.page.foot.quiet.text() == "" and buttons(host) == ["Pause", "End the day"]


@pytest.mark.parametrize("state", ["paused", "day ended", "quiet", "a quiet hour"])
def test_what_somebody_has_asked_for_goes_before_that(host: Host, state: str) -> None:
    host.tells(day(state, rev=2))
    before = host.page.foot.quiet.text(), buttons(host)
    host.page.apply_alone(True)
    assert (host.page.foot.quiet.text(), buttons(host)) == before


# -- a goal ------------------------------------------------------------------


def test_where_nothing_asks_for_a_goal_it_can_be_set_from_the_foot(host: Host) -> None:
    for state, there in (("no goal", True), ("the first minutes", False), ("two Macs", False), ("paused", False),
                         ("screen shared", False), ("nothing yet", False)):
        host.tells(day(state, rev=host.page._heard._rev + 1))
        assert host.page.foot.goal.isVisible() is there, state


def test_an_open_question_has_the_place_for_itself(host: Host) -> None:
    host.tells(day("no goal", rev=2))
    click(host.button("Pause"))
    assert not host.page.foot.goal.isVisible() and not host.page.foot.end.isVisible()
    click(host.button("Never mind"))
    assert buttons(host) == ["Pause", "Set a goal", "End the day"]


# -- what there is to press -------------------------------------------------


@pytest.mark.parametrize(("state", "there"), [
    ("two Macs", ["Pause", "End the day"]), ("a quiet hour", ["Pause", "End the day"]),
    ("screen shared", ["Pause", "End the day"]), ("paused", ["Resume", "End the day"]),
    ("day ended", ["Resume", "Quit Cortex"]), ("tomorrow is set", ["Resume", "Quit Cortex"]),
])
def test_the_day_can_be_ended_until_it_is_over_and_only_then_be_left(state: str, there: list[str]) -> None:
    """Also during a pause: whoever goes home then wants to have the day behind them."""

    host = opened()
    host.tells(day(state, rev=2))
    assert buttons(host) == there
    host.said.clear()
    click(host.button(there[1]))
    assert presses(host) == [("paused", END) if there[1] == "End the day" else ("remedy_wanted", "quit")]


def test_a_button_is_filled_only_where_something_waits_to_be_done(host: Host) -> None:
    """Nobody has to pause, and an evening does not have to be taken back."""

    for rev, (state, filled) in enumerate({
        "two Macs": [], "paused": ["Resume"], "quiet": [], "day ended": [], "nothing yet": [],
    }.items(), start=2):
        host.tells(day(state, rev=rev))
        assert [one.words for one in host.window.findChildren(Button) if one.isVisible() and one.kind == "main"] == filled
    host.page.apply_away(STOPPED)
    pump()
    assert is_filled(host.button("Start Cortex")) and not host.button("Show the log").kind == "main"


def test_the_first_button_stays_where_it_is_and_so_does_the_last(host: Host) -> None:
    """The words above it begin where it does, and at the right everything ends at one line too."""

    def edges(part: QWidget) -> tuple[int, int]:
        left = part.mapTo(host.window, QPoint(0, 0)).x()
        return left, left + part.width()

    places = set()
    for rev, state in enumerate(("two Macs", "paused", "writing", "day ended", "stopped"), start=2):
        host.tells(day("two Macs" if state in ("writing", "stopped") else state, rev=rev))
        if state == "writing":
            host.page.goal.begin()
        elif state == "stopped":
            host.page.apply_away(STOPPED)
        pump()
        words = buttons(host)
        first, last = host.button(words[0]), host.button(words[-1])
        places.add((first.mapTo(host.window, QPoint(0, 0)).toTuple(), edges(last)[1]))
        if state == "two Macs":
            assert edges(host.page.goal.headline) == (edges(first)[0], edges(last)[1])
            assert edges(host.button("Continue here"))[1] == edges(last)[1]
            assert edges(host.page.timetable) == (0, 400), "only the line of the day goes on beyond them"
        host.page.goal.end()
    assert places == {((24, 650), 376)}


# -- pausing ----------------------------------------------------------------


@pytest.mark.parametrize(("words", "act"), ANSWERS)
def test_every_answer_is_a_pause_and_takes_two_presses(host: Host, words: str, act: PauseAct) -> None:
    click(host.button("Pause"))
    assert host.said == [], "nothing is paused by asking"
    assert buttons(host) == ["15 min", "1 hour", "Until I say", "Never mind"], "for today one ends the day"
    click(host.button(words))
    assert host.said == [("paused", act)]


def test_never_mind_and_escape_pause_nothing(host: Host) -> None:
    for way in ("Never mind", "Escape"):
        click(host.button("Pause"))
        hit(Qt.Key.Key_Escape) if way == "Escape" else click(host.button(way))
        assert host.said == [] and buttons(host) == ["Pause", "End the day"]
        assert host.window.isVisible()


def test_after_a_press_everything_waits_for_the_answer(host: Host) -> None:
    """At once nothing hears a press any more. It shows only once somebody could notice a wait."""

    click(host.button("Pause"))
    asked = picture(host.page.foot)
    click(host.button("15 min"))
    assert picture(host.page.foot) == asked, "mostly the answer comes before anything would blink"
    for words in ("1 hour", "Never mind", "15 min"):
        click(host.button(words))
    host.notices_the_wait()
    assert "Pausing…" in host.words() and "15 min" not in host.words()
    click(host.page.foot.pause)
    click(host.button("End the day"))
    assert len(host.said) == 1, "a second press before the first is answered"
    host.tells(day(rev=2, title="something else has changed"))
    assert "Pausing…" in host.words(), "that was about something else"
    host.said.clear()
    host.tells(PAUSED.model_copy(update={"rev": 3}))
    assert "Resume" in host.words() and "Pausing…" not in host.words()
    click(host.button("Resume"))
    assert ("paused", RESUME) in host.said


def test_a_day_that_is_ended_during_a_pause_is_an_answer(host: Host) -> None:
    """The main button stays the same. It must not wait all the same."""

    host.tells(PAUSED)
    click(host.button("End the day"))
    host.tells(ENDED.model_copy(update={"rev": 2}))
    host.said.clear()
    click(host.button("Resume"))
    assert presses(host) == [("paused", RESUME)]


def test_a_pause_from_elsewhere_closes_an_open_question(host: Host) -> None:
    click(host.button("Pause"))
    host.tells(PAUSED.model_copy(update={"rev": 2}))
    assert buttons(host) == ["Resume", "End the day"]
    host.tells(day(rev=3))
    assert buttons(host) == ["Pause", "End the day"]


def test_an_answer_that_comes_at_once_is_all_there_is_to_see(host: Host) -> None:
    """From the question to "Resume", and nothing in between."""

    seen: list[list[str]] = []
    painted = host.page.foot.paintEvent
    host.page.foot.paintEvent = lambda event: (seen.append(buttons(host)), painted(event))  # type: ignore[method-assign]
    click(host.button("Pause"))
    answers_at_once(host)
    seen.clear()
    click(host.button("15 min"))
    pump(5)
    assert buttons(host) == ["Resume", "End the day"]
    assert ["Pause", "End the day"] not in seen, "for one picture it would say that nothing was pressed"


def test_a_question_does_not_wait_in_a_closed_window(host: Host) -> None:
    click(host.button("Pause"))
    host.window.close()
    host.window.show()
    pump()
    assert buttons(host) == ["Pause", "End the day"]


# -- without an answer ------------------------------------------------------


@pytest.mark.parametrize(("state", "words", "said", "still_so"), [
    (day(), ("Pause", "15 min"), ("paused", ANSWERS[0][1]), "It is not paused."),
    (day(), ("End the day",), ("paused", END), "The day goes on."),
    (PAUSED, ("Resume",), ("paused", RESUME), "It has not resumed."),
    (PAUSED, ("End the day",), ("paused", END), "The day goes on."),
    (ENDED, ("Resume",), ("paused", RESUME), "It has not resumed."),
])
def test_a_press_that_nobody_answers_is_said_and_can_be_made_again(
    state: DayView, words: tuple[str, ...], said: tuple[str, object], still_so: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whoever pauses before a meeting must not go there believing that it is paused."""

    host, heard = opened(state), []
    monkeypatch.setattr(text, "say", lambda _part, words: heard.append(words))
    host.said.clear()
    stood = place_of(host.button(words[0]))
    sentence = f"Cortex didn’t answer. {still_so}"
    for time in (1, 2):
        for one in words:
            click(host.button(one))
        assert sentence not in host.words(), "it is on its way again"
        host.waits_in_vain()
        assert sentence in host.words() and heard[-1] == sentence, "for those who listen too"
        assert presses(host) == [said] * time
        assert place_of(host.button(words[0])) == stood, "it is still under the pointer"


def test_an_answer_has_five_seconds(host: Host) -> None:
    """As in the browser."""

    click(host.button("End the day"))
    patience = [one.interval() for one in host.page.foot.findChildren(QTimer) if one.isActive()]
    assert max(patience) == 5_000


def test_what_was_said_about_a_press_goes_with_the_next_change_and_not_with_the_next_minute(host: Host) -> None:
    def there() -> bool:
        return any("didn’t answer" in words for words in host.words())

    def fails() -> None:
        click(host.button("End the day"))
        host.waits_in_vain()
        assert there()

    fails()
    host.tells(day(rev=2, detail="One hour twenty on it, since 14:08."))
    assert there(), "it is as true as before"
    host.tells(PAUSED.model_copy(update={"rev": 3}))
    assert not there()
    host.tells(day(rev=4))
    fails()
    click(host.button("Pause"))
    assert not there(), "the question has its place"
    click(host.button("Never mind"))
    fails()
    host.window.close()
    host.window.show()
    pump()
    assert not there(), "that was some time ago"


# -- pressed twice ----------------------------------------------------------


@pytest.mark.parametrize(("state", "words", "act"), [
    ("day ended", "Resume", RESUME), ("two Macs", "End the day", END), ("paused", "End the day", END),
])
def test_the_second_half_of_a_double_click_is_not_for_what_stands_there_by_then(
    state: str, words: str, act: PauseAct
) -> None:
    host = opened(day(state))
    answers_at_once(host)
    QTest.mouseDClick(*place_of(host.button(words)))
    pump()
    assert presses(host) == [("paused", act)] and not host.page.foot.pause.is_open


def test_the_second_half_of_a_double_click_on_never_mind_does_not_end_the_day(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One stands where the other was."""

    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    click(host.button("Pause"))
    where = place_of(host.button("Never mind"))
    QTest.mouseDClick(*where)
    pump()
    assert host.said == [] and buttons(host) == ["Pause", "End the day"]


@pytest.mark.parametrize(("state", "words", "act", "here"), [
    ("paused", "Resume", RESUME, "Pause"), ("two Macs", "End the day", END, "Resume"),
])
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space])
def test_a_key_pressed_twice_presses_once(
    state: str, words: str, act: PauseAct, here: str, key: Qt.Key, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keyboard is by then on what takes the press back, for whoever wants that."""

    host = opened(day(state))
    answers_at_once(host)
    host.button(words).setFocus(Qt.FocusReason.TabFocusReason)
    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    for _ in range(2):
        hit(key)
    assert presses(host) == [("paused", act)] and not host.page.foot.pause.is_open
    assert host.button(here).hasFocus()
    QTest.mouseClick(*place_of(host.button(here)))
    assert host.page.foot.pause.is_open or len(presses(host)) == 2, "a click is meant"


def test_a_moment_later_the_key_is_heard(monkeypatch: pytest.MonkeyPatch) -> None:
    host = opened(PAUSED)
    answers_at_once(host)
    host.button("Resume").setFocus(Qt.FocusReason.TabFocusReason)
    monkeypatch.setattr(Ask, "JUST_NOW", 0.05)
    hit(Qt.Key.Key_Return)

    def is_heard() -> bool:
        hit(Qt.Key.Key_Return)
        return host.page.foot.pause.is_open

    until(is_heard, 10)


# -- the keyboard -----------------------------------------------------------


@pytest.mark.parametrize("by_key", [True, False])
def test_whoever_pauses_with_the_keyboard_can_resume_with_the_next_key(host: Host, by_key: bool) -> None:
    reason = Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.OtherFocusReason
    host.button("Pause").setFocus(reason)
    hit(Qt.Key.Key_Space)
    hit(Qt.Key.Key_Space)
    assert host.said == [("paused", ANSWERS[0][1])]
    host.tells(PAUSED.model_copy(update={"rev": 2}))
    here = host.button("Resume")
    assert here.hasFocus() and (ring_of(here).around is here) is by_key
    hit(Qt.Key.Key_Return)
    assert host.said[-1] == ("paused", RESUME)
    host.tells(day(rev=3))
    assert host.button("Pause").hasFocus()


@pytest.mark.parametrize("state", ["two Macs", "paused"])
def test_after_the_day_is_ended_the_keyboard_is_on_what_takes_it_back(state: str) -> None:
    host = opened(day(state))
    host.button("End the day").setFocus(Qt.FocusReason.TabFocusReason)
    hit(Qt.Key.Key_Return)
    host.tells(ENDED.model_copy(update={"rev": 2}))
    assert host.button("Resume").hasFocus(), "and not on the one that quits"


def test_whoever_starts_cortex_with_the_keyboard_finds_it_there_again(host: Host) -> None:
    """For some seconds there is nothing to press."""

    for goes_elsewhere in (False, True):
        host.page.apply_away(STOPPED)
        host.button("Start Cortex").setFocus(Qt.FocusReason.TabFocusReason)
        hit(Qt.Key.Key_Space)
        host.page.apply_away(STARTING)
        pump()
        assert host.window.focusWidget() is host.window
        if goes_elsewhere:
            host.page.goal.headline.show()
            host.page.goal.headline.setFocus(Qt.FocusReason.TabFocusReason)
        host.tells(day(rev=1), back=True)
        pause = host.button("Pause")
        assert pause.hasFocus() is not goes_elsewhere
        assert (ring_of(pause).around is pause) is not goes_elsewhere, "with the ring they came with"


def test_one_key_pauses_and_the_same_key_takes_it_back(host: Host) -> None:
    """Without a question: whoever wants to choose for how long presses the button."""

    host.window.setFocus()
    host.page.pause_or_resume()
    host.notices_the_wait()
    assert host.said == [("paused", UNTIL_I_SAY)] and "Pausing…" in host.words()
    host.page.pause_or_resume()
    assert len(host.said) == 1, "that is on its way"
    host.tells(PAUSED.model_copy(update={"rev": 2}))
    host.page.pause_or_resume()
    assert presses(host) == [("paused", UNTIL_I_SAY), ("paused", RESUME)]
    host.tells(day(rev=3))
    click(host.button("Pause"))
    host.page.pause_or_resume()
    assert presses(host)[2:] == [("paused", UNTIL_I_SAY)] and not host.page.foot.pause.is_open
    host.waits_in_vain()
    assert "Cortex didn’t answer. It is not paused." in host.words()


@pytest.mark.parametrize("away", [STARTING, STOPPING, STOPPED])
def test_the_key_is_one_for_a_pause_and_for_nothing_else(host: Host, away: Away) -> None:
    host.page.apply_away(away)
    pump()
    host.page.pause_or_resume()
    assert presses(host) == []


# -- without Cortex ---------------------------------------------------------


def test_it_can_be_started_from_here(host: Host) -> None:
    """Whoever carries the press answers at once, and nobody waits for a document."""

    host.page.remedy_wanted.connect(lambda what: host.page.apply_away(STARTING))
    host.page.apply_away(STOPPED)
    pump()
    assert {STOPPED.title, STOPPED.text} <= set(host.words())
    host.said.clear()
    click(host.button("Start Cortex"))
    assert host.said == [("remedy_wanted", "start")]
    assert "Starting Cortex." in host.words() and buttons(host) == []
    host.tells(day(rev=0), back=True)
    assert buttons(host) == ["Pause", "End the day"]


@pytest.mark.parametrize("kind", get_args(Kind))
def test_what_happened_stands_where_the_goal_would_be_and_below_it_what_helps(host: Host, kind: Kind) -> None:
    away = after(kind)
    host.page.apply_away(away)
    pump()
    words = host.words()
    assert away.title in words and "".join(away.text.split()) in "".join("".join(words).split())
    first, last = [name for name in away.remedies if name != "quit"], [away.to_quit] if away.remedies else []
    assert buttons(host) == [SAYS[name] for name in first] + last
    host.said.clear()
    for name in away.remedies:
        click(host.button(SAYS[name]))
        if name == "anew":
            assert {"Put the old one aside", "Never mind"} <= {*buttons(host)}, "that is a question"
            click(host.button("Put the old one aside"))
    assert host.said == [("remedy_wanted", name) for name in away.remedies]


def test_the_words_for_quitting_follow_if_there_is_another_one_or_none_any_more(host: Host) -> None:
    """Also where the same helps against both."""

    for kind, words in (("other account", "Quit this one"), ("taken", "Quit Cortex"), ("other account", "Quit this one")):
        host.page.apply_away(after(kind))
        pump()
        assert buttons(host) == ["Try again", words]


def test_while_it_stops_there_is_nothing_to_press(host: Host) -> None:
    host.page.apply_away(STOPPING)
    pump()
    assert "Stopping Cortex." in host.words() and buttons(host) == []
    assert "Quit Cortex" not in [spoken(stop) for stop in chain(host.window)]
