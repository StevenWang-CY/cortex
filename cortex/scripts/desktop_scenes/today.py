"""The place "Today" in every state of ``contracts/views.json``, and in those that no document tells of."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from typing import TYPE_CHECKING, cast
from zoneinfo import ZoneInfo

from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.views.now import Running
from cortex.apps.desktop_shell.views.today.model import PAUSES, STOPS_WITHIN_MS
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.schemas.views import DayView, Lane, PickUp, Quieted
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene, documents
from cortex.services.presentation.words import HOUR_MS, Calendar

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.days.page import DaysPage
    from cortex.apps.desktop_shell.views.settings.page import SettingsPage

ZONE = ZoneInfo("Europe/Berlin")
"""Where the days of the contract were."""


def day(state: str, **other: object) -> DayView:
    return DayView.model_validate(documents("day")[state]).model_copy(update=other)


def page(view: DayView | None = None, running: Running = "running", later: int = 0) -> TodayPage:
    """The page so many milliseconds after its document was written, with the line already drawn."""

    drawn = {FirstLook.KEY: view.day} if view else {}
    made = TodayPage(
        drawn, calendar=lambda: Calendar(ZONE),
        now=lambda: (view.table.now or 0) + later if view else 0,
    )
    made.apply_running(running)
    if view is not None:
        made.apply_day(view)
    return made


class Elsewhere(QWidget):
    """Stands in for a place that nobody goes to here."""

    SIZE = (860, 640)
    LEAST = (640, 480)

    def open(self, page: str) -> None:
        self.opened = page

    def close_day(self) -> None:
        self.opened = ""


def shown(made: TodayPage) -> MainWindow:
    days, settings = cast("DaysPage", Elsewhere()), cast("SettingsPage", Elsewhere())
    return MainWindow(made, days, settings, {})


def in_full(window: MainWindow) -> MainWindow:
    """As high as all there is to see at Today."""

    wide, below = window.width(), (window.today.page.content, window.today.foot)
    needed = window.head.height() + sum(part.heightForWidth(wide) for part in below) + 1
    window.resize(wide, max(window.height(), needed))
    return window


def scenes() -> Iterator[Scene]:
    for name in documents("day"):
        yield Scene(f"today, {name}", partial(_state, name), view=True)
    for running in ("starting", "stopping", "stopped"):
        yield Scene(f"today, {running}", partial(_apart, running, None), view=True)
    yield Scene("today, stopped after a day", partial(_apart, "stopped", "two Macs"), view=True)
    yield Scene("today, not started", _not_started, view=True)
    yield Scene("today, still stopping", _still_stopping, view=True)
    yield Scene("today, the next morning", partial(_next_morning, "two Macs"), view=True)
    yield Scene("today, the next morning in quiet hours", partial(_next_morning, "quiet"), view=True)
    yield Scene("today, paused while others look on", _paused_and_looked_on, view=True)
    yield Scene("today, writing the first goal", partial(_writing, "nothing yet"), view=True, foreign=True)
    yield Scene("today, writing another goal", partial(_writing, "two Macs"), view=True, foreign=True)
    yield Scene("today, writing over a long goal", partial(_writing, "a long goal"), view=True, foreign=True)
    yield Scene("today, writing in Chinese", partial(_writing, "a Chinese goal", "，再读一遍"), view=True, foreign=True)
    yield Scene("today, pause for how long", partial(_after, "two Macs", _ask), view=True)
    yield Scene("today, waiting for the pause", partial(_after, "two Macs", _pause), view=True)
    yield Scene("today, no answer to the pause", partial(_after, "two Macs", _pause_in_vain), view=True)
    yield Scene("today, no answer to the goal", partial(_after, "two Macs", _goal_in_vain), view=True, foreign=True)
    yield Scene("today, no answer to tomorrow", partial(_after, "day ended", _tomorrow_in_vain), view=True)
    yield Scene("today, eight Macs", _eight_macs, view=True)
    yield Scene("today, long words", _long_words, view=True)
    yield Scene("today, Chinese words", _chinese_words, view=True)


def _state(name: str) -> QWidget:
    return shown(page(day(name)))


def _apart(running: Running, state: str | None) -> QWidget:
    return shown(page(day(state) if state else None, running))


def _not_started() -> QWidget:
    made = page(None, "starting")
    made.apply_running(
        "stopped", "Cortex didn’t start.", "Another Cortex is running on this Mac. Quit that one, and try again."
    )
    return shown(made)


def _still_stopping() -> QWidget:
    clock = [0]
    made = TodayPage({}, calendar=lambda: Calendar(ZONE), now=lambda: clock[0])
    made.apply_running("stopping")
    clock[0] = STOPS_WITHIN_MS
    return shown(made)


def _next_morning(state: str) -> QWidget:
    """Nobody has told anything since yesterday at 15:28."""

    view = day(state)
    if view.quieted is not None:
        until = (view.table.now or 0) + 19 * HOUR_MS
        quiet = Quieted(kind="quiet", until=until, title="No suggestions until tomorrow at 10:28")
        view = view.model_copy(update={"quieted": quiet})
    return shown(page(view, later=18 * HOUR_MS))


def _paused_and_looked_on() -> QWidget:
    """As the daemon composes it: the pause, and nothing that is only the person's business."""

    paused, looked_on = day("paused"), day("screen shared")
    quieted = paused.quieted and paused.quieted.model_copy(update={"detail": ""})
    return shown(page(looked_on.model_copy(update={
        "title": paused.title, "detail": "", "quieted": quieted,
    })))


def _after(state: str, does: Callable[[TodayPage], None]) -> QWidget:
    made = page(day(state))
    window = shown(made)
    window.show_place("today")
    while not window.isActiveWindow():
        QApplication.processEvents()
    does(made)
    return in_full(window)


def _writing(state: str, typed: str = "") -> QWidget:
    def write(made: TodayPage) -> None:
        made.goal.begin()
        if made.goal.field is not None and typed:
            made.goal.field.line.end(False)
            made.goal.field.line.insert(typed)

    return _after(state, write)


def _ask(made: TodayPage) -> None:
    made.foot.pause.open()


def _pause(made: TodayPage) -> None:
    _, act = PAUSES[0]
    made.foot.pause.answered.emit(act)


def nobody_answers(made: TodayPage) -> None:
    """The time in which an answer could have come is over."""

    for waiting in made.findChildren(Waiting):
        waiting.give_up()


def _pause_in_vain(made: TodayPage) -> None:
    _pause(made)
    nobody_answers(made)


def _goal_in_vain(made: TodayPage) -> None:
    made.goal.begin()
    if made.goal.field is not None:
        made.goal.field.line.insert("answer the reviewers")
        made.goal.field.line.returnPressed.emit()
    nobody_answers(made)


def _tomorrow_in_vain(made: TodayPage) -> None:
    made.evening.begin.entries[0].click()
    nobody_answers(made)


def _eight_macs() -> QWidget:
    view = day("two Macs")
    names = ["Mac Studio", "Mac mini", "iMac", "MacBook Air", "Mac Pro", "The one in the lab", CHINESE]
    lanes = (view.table.lanes[0], *(Lane(label=name) for name in names))
    return in_full(shown(page(view.model_copy(update={"table": view.table.model_copy(update={"lanes": lanes})}))))


def _long_words() -> QWidget:
    rows = tuple(PickUp(id=str(number), title=LONG, detail="documentation.of-every-library.example.org") for number in range(5))
    closed = PickUp(id="closed", title=LONG, note="Only on the MacBook Pro I carry around with me")
    return in_full(shown(page(day(
        "quiet", title=f"{LONG}, and draw the three pictures that belong to it, one for each kind of failure",
        pick_up=(*rows, closed), continue_from="The MacBook Pro I carry around with me",
        detail=f"{LONG}.",
    ))))


def _chinese_words() -> QWidget:
    rows = tuple(PickUp(id=str(number), title=f"{CHINESE}，再读一遍", detail="第八页，共二十四页") for number in range(3))
    return shown(page(day("two Macs", title="把分布式系统那一章写完，让从没见过防护令牌的读者也能明白", pick_up=rows)))
