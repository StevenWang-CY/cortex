"""The last line of Today: pausing, resuming, ending the day, starting and quitting."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.libs.schemas.views import DayView, PauseAct
from cortex.tests.support.desktop import chain, pump, spoken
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
    """What there is to press in the last line, from left to right."""

    there = [one for one in host.page.foot.findChildren(Button) if one.isVisible()]
    return [one.words for one in sorted(there, key=lambda one: one.mapTo(host.window, QPoint(0, 0)).x())]


def presses(host: Host) -> list[tuple[str, object]]:
    return [said for said in host.said if said[0] != "still"]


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
        host.tells(day(state, rev=host.page._latest._rev + 1))

    host.page.paused.connect(answer)


# -- what there is to press -------------------------------------------------


@pytest.mark.parametrize(("state", "there"), [
    ("two Macs", ["Pause", "End the day"]), ("quiet", ["Pause", "End the day"]),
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
    assert presses(host) == ([("paused", END)] if there[1] == "End the day" else [("quit_wanted", None)])


def test_one_button_is_filled_and_it_stays_where_it_is(host: Host) -> None:
    """Whatever there is to press most of all, nobody has to look for it. The words above it
    begin where it does, and at the right everything ends at one line too."""

    def edges(part: QWidget) -> tuple[int, int]:
        left = part.mapTo(host.window, QPoint(0, 0)).x()
        return left, left + part.width()

    places = set()
    for rev, state in enumerate(("two Macs", "paused", "writing", "day ended", "stopped"), start=2):
        host.tells(day("two Macs" if state in ("writing", "stopped") else state, rev=rev))
        if state == "writing":
            host.page.goal.begin()
        elif state == "stopped":
            host.page.apply_running("stopped")
        pump()
        there = [one for one in host.window.findChildren(Button) if one.isVisible()]
        [main] = [one for one in there if one.kind == "main"]
        [last] = [one for one in there if one.words in ("End the day", "Quit Cortex")]
        places.add((main.mapTo(host.window, QPoint(0, 0)).toTuple(), edges(last)[1]))
        if state == "two Macs":
            assert edges(host.page.goal.headline) == (edges(main)[0], edges(last)[1])
            assert edges(host.button("Continue here"))[1] == edges(last)[1]
            assert edges(host.page.timetable) == (0, 400), "only the line of the day goes on beyond them"
        host.page.goal.end()
    assert places == {((24, 650), 376)}


# -- pausing ----------------------------------------------------------------


@pytest.mark.parametrize(("words", "act"), ANSWERS)
def test_every_answer_is_a_pause_and_takes_two_presses(host: Host, words: str, act: PauseAct) -> None:
    click(host.button("Pause"))
    assert host.said == [], "nothing is paused by asking"
    assert buttons(host) == ["15 min", "1 hour", "Until I say", "Keep going"], "for today one ends the day"
    click(host.button(words))
    assert host.said == [("paused", act)]


def test_keep_going_and_escape_pause_nothing(host: Host) -> None:
    for way in ("Keep going", "Escape"):
        click(host.button("Pause"))
        hit(Qt.Key.Key_Escape) if way == "Escape" else click(host.button(way))
        assert host.said == [] and buttons(host) == ["Pause", "End the day"]
        assert host.window.isVisible()


def test_after_a_press_everything_waits_for_the_answer(host: Host) -> None:
    click(host.button("Pause"))
    click(host.button("15 min"))
    assert "Pausing…" in host.words()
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
    (ENDED, ("Quit Cortex",), ("quit_wanted", None), "It is still running."),
    (None, ("Start Cortex",), ("start_wanted", None), "It has not started."),
])
def test_a_press_that_nobody_answers_is_said_and_can_be_made_again(
    state: DayView | None, words: tuple[str, ...], said: tuple[str, object], still_so: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whoever pauses before a meeting must not go there believing that it is paused."""

    host, heard = opened(state), []
    monkeypatch.setattr(text, "say", lambda _part, words: heard.append(words))
    if state is None:
        host.page.apply_running("stopped")
        pump()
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
    click(host.button("Keep going"))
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
    QTest.qWait(120)
    hit(Qt.Key.Key_Return)
    assert host.page.foot.pause.is_open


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
        host.page.apply_running("stopped")
        host.button("Start Cortex").setFocus(Qt.FocusReason.TabFocusReason)
        hit(Qt.Key.Key_Space)
        host.page.apply_running("starting")
        pump()
        assert host.window.focusWidget() is host.window
        if goes_elsewhere:
            host.page.goal.headline.show()
            host.page.goal.headline.setFocus(Qt.FocusReason.TabFocusReason)
        host.tells(day(rev=1), "running")
        pause = host.button("Pause")
        assert pause.hasFocus() is not goes_elsewhere
        assert (ring_of(pause).around is pause) is not goes_elsewhere, "with the ring they came with"


def test_one_key_pauses_and_the_same_key_takes_it_back(host: Host) -> None:
    """Without a question: whoever wants to choose for how long presses the button."""

    host.window.setFocus()
    host.page.pause_or_resume()
    pump()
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


@pytest.mark.parametrize("running", ["starting", "stopping", "stopped"])
def test_the_key_is_one_for_a_pause_and_for_nothing_else(host: Host, running: str) -> None:
    host.page.apply_running(running)
    pump()
    host.page.pause_or_resume()
    assert presses(host) == []


# -- without Cortex ---------------------------------------------------------


def test_it_can_be_started_from_here(host: Host) -> None:
    host.page.apply_running("stopped")
    pump()
    assert "Cortex isn’t running on this Mac." in " ".join(host.words())
    host.said.clear()
    click(host.button("Start Cortex"))
    click(host.page.foot.start)
    assert host.said == [("start_wanted", None)] and "Starting…" in host.words()
    host.page.apply_running("starting")
    pump()
    assert "Starting Cortex." in host.words() and buttons(host) == []
    host.tells(day(rev=0), "running")
    assert buttons(host) == ["Pause", "End the day"]


def test_why_it_did_not_start_stands_where_the_goal_would_be(host: Host) -> None:
    host.page.apply_running("starting")
    host.page.apply_running("stopped", "Cortex didn’t start.", "Another Cortex is running on this Mac.")
    pump()
    assert {"Cortex didn’t start.", "Another Cortex is running on this Mac."} <= set(host.words())
    assert buttons(host) == ["Start Cortex", "Quit Cortex"]


def test_a_stop_that_hangs_is_no_dead_end(host: Host) -> None:
    """There is a way out again after the time in which it should have been done."""

    host.page.apply_running("stopping")
    pump()
    assert "Stopping Cortex." in host.words() and buttons(host) == []
    assert "Quit Cortex" not in [spoken(stop) for stop in chain(host.window)]
    late = host.page._too_long
    assert late.isActive() and 21_000 < late.interval() <= 25_000, "and it comes by itself"
    host.clock[0] += 20_000
    late.timeout.emit()
    pump()
    assert "Cortex may still be running." in " ".join(host.words()) and buttons(host) == ["Quit Cortex"]
    host.said.clear()
    click(host.button("Quit Cortex"))
    assert host.said == [("quit_wanted", None)]
    host.page.apply_running("stopping")
    pump()
    assert "Stopping Cortex." in host.words() and buttons(host) == [], "it tries once more"
    host.page.apply_running("stopped")
    pump()
    assert buttons(host) == ["Start Cortex", "Quit Cortex"]
