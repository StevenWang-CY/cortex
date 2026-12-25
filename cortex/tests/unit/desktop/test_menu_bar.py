"""The mark in the menu bar: what its menu says, and what comes of pressing it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import get_args

import pytest
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.mark import menu_icon
from cortex.apps.desktop_shell.ui.typeset import natural_width
from cortex.apps.desktop_shell.views.menubar.menu import MenuBar
from cortex.apps.desktop_shell.views.now import STARTING, STOPPING, Kind
from cortex.apps.desktop_shell.views.remedies import SAYS
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import DayView, PauseAct, Quieted
from cortex.scripts.desktop_scenes import LONG, STOPPED, after, documents
from cortex.scripts.desktop_scenes.today import ZONE
from cortex.services.presentation.words import HOUR_MS, LOOKED_ON, Calendar
from cortex.tests.support.today import NOW, day, main_window

FIXED = ["Open Cortex", "Settings…", "Quit Cortex"]
"""They stand at the end of the menu whatever there is to say."""


@dataclass
class Bar:
    """The menu as somebody sees it who opens it, and everything it has said."""

    icon: MenuBar
    clock: list[int]
    said: list[tuple[str, object]] = field(default_factory=list)

    def rows(self, menu: QMenu | None = None) -> list[QAction]:
        self.icon.menu.aboutToShow.emit()
        return [row for row in (menu or self.icon.menu).actions() if row.isVisible() and not row.isSeparator()]

    def words(self) -> list[str]:
        return [row.text().replace("&&", "&") for row in self.rows()]

    def press(self, words: str, menu: QMenu | None = None) -> None:
        [row] = [row for row in self.rows(menu) if row.text() == words]
        row.trigger()

    def tells(self, view: DayView) -> None:
        self.clock[0] = view.table.now or self.clock[0]
        self.icon.apply_day(view)

    def parted(self) -> bool:
        """Whether the mark stands there as two bars, whoever has opened the menu or not."""

        there = [self.icon.icon(), menu_icon(held=True), menu_icon(held=False)]
        shown, still, going = (one.pixmap(18, 18).toImage() for one in there)
        assert still != going and shown in (still, going) and self.icon.icon().isMask()
        return shown == still


@pytest.fixture
def bar(qt: QApplication) -> Bar:
    clock = [NOW]
    made = Bar(MenuBar(qt, calendar=lambda: Calendar(ZONE), clock=lambda: clock[0]), clock)
    for name in ("paused", "remedy_wanted"):
        getattr(made.icon, name).connect(lambda what, name=name: made.said.append((name, what)))
    for name in ("open_wanted", "suggestion_wanted", "settings_wanted"):
        getattr(made.icon, name).connect(lambda name=name: made.said.append((name, None)))
    made.icon.apply_away(None)
    made.icon.apply_day(day())
    return made


# -- what it says -----------------------------------------------------------


@pytest.mark.parametrize("state", list(documents("day")))
def test_it_says_the_first_lines_of_today_and_nothing_else(bar: Bar, state: str) -> None:
    """No number, no gauge and no word that is not in the document."""

    view = day(state, rev=2)
    bar.tells(view)
    quieted = view.quieted
    kind = quieted.kind if quieted is not None else ""
    presses = {"pause": ["Resume", "End the day"], "day": ["Resume"]}.get(kind, ["Pause"])
    presses += ["Speak again"] if state == "quiet" else []
    words = bar.words()
    assert words[-len(presses) - 3:] == [*presses, *FIXED]
    quiet = f"{quieted.title}." if quieted is not None and kind == "quiet" else ""
    assert "".join(words[:-len(presses) - 3]).replace(" ", "") == f"{view.title}{view.detail}{quiet}".replace(" ", "")


def test_the_menu_belongs_to_the_mark_and_has_four_parts(bar: Bar) -> None:
    assert bar.icon.contextMenu() is bar.icon.menu
    bar.rows()
    parts: list[list[str]] = [[]]
    for row in bar.icon.menu.actions():
        if row.isSeparator():
            parts.append([])
        elif row.isVisible():
            parts[-1].append(row.text())
    assert parts[0][0] == day().title
    assert parts[1:] == [["Pause"], ["Open Cortex", "Settings…"], ["Quit Cortex"]]


def test_it_is_there_before_anything_is_known(qt: QApplication) -> None:
    icon = MenuBar(qt, calendar=lambda: Calendar(ZONE))
    assert not icon.icon().isNull() and icon.icon().isMask()
    assert icon.toolTip() == "Starting Cortex."


def test_the_goal_leads_to_cortex_and_what_is_said_about_it_only_stands_there(bar: Bar) -> None:
    title, *detail = bar.rows()[:-4]
    title.trigger()
    assert bar.said == [("open_wanted", None)] and detail
    assert title.isEnabled() and not any(row.isEnabled() for row in detail)


def test_a_menu_does_not_get_as_wide_as_what_somebody_has_written(bar: Bar) -> None:
    bar.tells(day(rev=2, title=LONG * 3, detail=LONG * 3))
    rows = bar.words()[:-4]
    assert len(rows) == 7 and all(natural_width(row, face("body")) <= 300 for row in rows)
    assert rows[2].endswith("…") and rows[6].endswith("…"), "and it says that there is more"


def test_a_goal_may_have_an_ampersand(bar: Bar) -> None:
    """Qt would take it for a shortcut and show "RD report"."""

    bar.tells(day(rev=2, title="R&D report"))
    assert bar.rows()[0].text() == "R&&D report"


def test_on_a_shared_screen_nobody_reads_what_it_is_about(bar: Bar) -> None:
    paused = day("paused")
    bar.tells(day("screen shared", rev=2, title=paused.title, detail="", quieted=paused.quieted))
    words = " ".join(bar.words())
    assert bar.words()[:2] == ["Paused until 16:32.", LOOKED_ON[0]]
    assert "parser" not in words and "Mac Studio" not in words


def test_the_next_morning_it_does_not_tell_of_yesterday(bar: Bar) -> None:
    bar.clock[0] = NOW + 18 * HOUR_MS
    assert bar.words()[:2] == ["What are you working on?", "You stopped yesterday at 15:27."]


def test_a_pause_that_has_ended_over_night_is_not_offered_to_be_ended(bar: Bar) -> None:
    """Nobody tells the menu anything while the Mac is closed. It looks when it is opened."""

    until = NOW + HOUR_MS
    bar.tells(day("paused", rev=2, quieted=Quieted(kind="pause", until=until, title="Paused until 16:28")))
    assert "Resume" in bar.words() and "Pause" not in bar.words()
    bar.clock[0] = NOW + 18 * HOUR_MS
    assert "Pause" in bar.words() and not {"Resume", "End the day"} & set(bar.words()) and not bar.parted()


def test_an_old_document_changes_nothing(bar: Bar) -> None:
    bar.tells(day(rev=5, title="the newer one"))
    bar.tells(day(rev=4, title="the older one"))
    assert bar.words()[0] == "the newer one"


# -- the mark ---------------------------------------------------------------


def test_the_mark_parts_into_two_bars_whenever_nothing_is_measured(bar: Bar) -> None:
    """Also when Cortex isn't there, and before anybody has opened the menu."""

    assert not bar.parted() and bar.icon.toolTip() == "Cortex"
    for rev, (state, tip) in enumerate((
        ("paused", "Cortex. Paused until 16:32."), ("day ended", "Cortex. Done for today."),
    )):
        bar.tells(day(state, rev=2 * rev + 2))
        assert bar.parted() and bar.icon.toolTip() == tip
        bar.tells(day(rev=2 * rev + 3))
        assert not bar.parted() and bar.icon.toolTip() == "Cortex"
    for away in (STOPPING, STOPPED, STARTING):
        bar.icon.apply_away(away)
        assert bar.parted() and bar.icon.toolTip() == away.title
    bar.icon.apply_away(None)
    bar.icon.apply_day(day(rev=0))
    assert not bar.parted()


def test_the_mark_is_not_drawn_anew_for_every_document(bar: Bar) -> None:
    drawn = bar.icon.icon().cacheKey()
    bar.tells(day(rev=2, detail="One hour twenty on it, since 14:08."))
    assert bar.icon.icon().cacheKey() == drawn


def test_the_goal_is_not_shown_to_whoever_passes_the_mark_with_the_pointer(bar: Bar) -> None:
    assert "parser" not in bar.icon.toolTip()


# -- pressing ---------------------------------------------------------------


@pytest.mark.parametrize(("words", "act"), [
    ("15 min", PauseAct(kind="pause", minutes=15)), ("1 hour", PauseAct(kind="pause", minutes=60)),
    ("Until I say", PauseAct(kind="pause")), ("End the day", PauseAct(kind="day")),
])
def test_pause_asks_for_how_long(bar: Bar, words: str, act: PauseAct) -> None:
    assert [row.text() for row in bar.rows(bar.icon.pause)] == ["15 min", "1 hour", "Until I say", "End the day"]
    bar.press(words, bar.icon.pause)
    assert bar.said == [("paused", act)]


@pytest.mark.parametrize(("words", "act"), [
    ("Resume", PauseAct(kind="resume")), ("End the day", PauseAct(kind="day")),
])
def test_a_pause_is_over_with_one_press_and_so_is_the_day(bar: Bar, words: str, act: PauseAct) -> None:
    bar.tells(day("paused", rev=2))
    bar.press(words)
    assert bar.said == [("paused", act)]


def test_whoever_has_asked_for_quiet_can_end_it_here_as_well(bar: Bar) -> None:
    assert "Speak again" not in bar.words()
    bar.tells(day("quiet", rev=2))
    bar.press("Speak again")
    assert bar.said == [("paused", PauseAct(kind="resume"))]
    bar.tells(day("a quiet hour", rev=3))
    assert "Speak again" not in bar.words()


@pytest.mark.parametrize(("words", "said"), [
    ("Open Cortex", ("open_wanted", None)), ("Settings…", ("settings_wanted", None)),
    ("Quit Cortex", ("remedy_wanted", "quit")),
])
def test_every_row_does_what_it_says(bar: Bar, words: str, said: tuple[str, object]) -> None:
    bar.press(words)
    assert bar.said == [said]


def test_a_window_that_could_not_be_shown_is_named_where_it_was_asked_for(bar: Bar) -> None:
    assert "This window can’t be shown." not in bar.words()
    bar.icon.apply_missing(True)
    assert bar.words()[-5:] == ["This window can’t be shown.", "Show the log", *FIXED]
    bar.press("This window can’t be shown.")
    bar.press("Show the log")
    assert bar.said == [("remedy_wanted", "log")]
    bar.icon.apply_away(STOPPED)
    assert bar.words().count("Show the log") == 1, "Cortex has stopped, and that leads to it as well"
    bar.icon.apply_away(None)
    bar.icon.apply_missing(True, log=False)
    assert bar.words()[-4:] == ["This window can’t be shown.", *FIXED], "there is no log to be shown"
    bar.icon.apply_missing(False)
    assert "This window can’t be shown." not in bar.words()


def test_whoever_has_no_mouse_can_get_to_the_card(bar: Bar) -> None:
    """It never takes the keyboard by itself, so there has to be a way to give it to it."""

    assert "Show the suggestion" not in bar.words()
    bar.icon.apply_suggestion(True)
    bar.press("Show the suggestion")
    assert bar.said == [("suggestion_wanted", None)]
    bar.icon.apply_suggestion(False)
    assert "Show the suggestion" not in bar.words()


@pytest.mark.parametrize("kind", get_args(Kind))
def test_without_cortex_it_says_why_and_offers_what_helps(bar: Bar, kind: Kind) -> None:
    """All but what needs a question first. For that there is the window."""

    away = after(kind)
    bar.icon.apply_away(away)
    helps = [name for name in away.remedies if name not in ("quit", "anew")]
    words = bar.words()
    assert words[0] == away.title and words[-len(FIXED) :] == [*FIXED[:-1], away.to_quit]
    assert "".join(words[1 : -len(FIXED) - len(helps)]).replace(" ", "") == away.text.replace(" ", "")
    for name in helps:
        bar.press(SAYS[name])
    assert bar.said == [("remedy_wanted", name) for name in helps]


def test_quit_is_not_pressed_twice(bar: Bar) -> None:
    for away, can in ((None, True), (STARTING, True), (STOPPED, True), (STOPPING, False)):
        bar.icon.apply_away(away)
        bar.rows()
        assert bar.icon.quit.isEnabled() is can


@pytest.mark.parametrize(("state", "words", "still_so"), [
    ("two Macs", "15 min", "It is not paused."), ("two Macs", "End the day", "The day goes on."),
    ("paused", "Resume", "It has not resumed."),
])
def test_a_press_that_nobody_answers_is_said_when_the_menu_is_opened_again(
    bar: Bar, state: str, words: str, still_so: str
) -> None:
    """By the time an answer could have come it is closed. It is said once, for that was then."""

    bar.tells(day(state, rev=2))
    before, sentence = bar.words(), f"Cortex didn’t answer. {still_so}"
    bar.press(words, bar.icon.pause if state == "two Macs" else None)
    bar.icon.menu.aboutToHide.emit()
    assert bar.words() == before, "it is on its way"
    bar.icon.findChild(Waiting).give_up()
    assert sentence in " ".join(bar.words()) and bar.words()[0] == before[0]
    bar.icon.menu.aboutToHide.emit()
    assert bar.words() == before


def test_a_press_that_is_answered_leaves_no_complaint(bar: Bar) -> None:
    bar.press("Until I say", bar.icon.pause)
    bar.tells(day(rev=2, detail="One hour twenty on it, since 14:08."))
    assert bar.icon.findChild(Waiting).on, "that was about something else"
    bar.tells(day("paused", rev=3))
    bar.icon.findChild(Waiting).give_up()
    assert "didn’t answer" not in " ".join(bar.words())


def test_the_keys_beside_its_rows_are_what_they_are_in_the_window_and_do_not_disturb_it(bar: Bar) -> None:
    def keys(row: QAction) -> str:
        return row.shortcut().toString()

    bar.rows()
    [until_i_say] = [row for row in bar.icon.pause.actions() if row.text() == "Until I say"]
    assert [keys(row) for row in (until_i_say, bar.icon.resume)] == ["Ctrl+Shift+P"] * 2
    assert {keys(row) for row in bar.rows()} == {"", "Ctrl+,", "Ctrl+Q"}
    made, said = main_window(), []
    made.today.paused.connect(said.append)
    QTest.keySequence(made, QKeySequence("Ctrl+Shift+P"))
    assert said == [PauseAct(kind="pause")]
    QTest.keySequence(made, QKeySequence("Ctrl+,"))
    assert made.place == "settings" and bar.said == []


def test_there_are_no_figures_of_its_own(bar: Bar) -> None:
    bar.tells(day(rev=2, title="a goal", detail="Just begun."))
    figures = re.findall(r"\d", " ".join(bar.words()))
    assert figures == [] and not [word for word in bar.words() if "%" in word]
