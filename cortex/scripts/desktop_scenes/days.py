"""The place "Days": the list, and one day of it, in every state."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.keyboard import give_keyboard
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.session_report import BreakRecord, SessionReport, SuggestionRecord
from cortex.libs.schemas.views import DaysView, DayView, Lane, Mark, PastDay, Stroke
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED, Scene, documents
from cortex.scripts.generate_view_contracts import ORDINARY
from cortex.services.presentation.day import compose_days
from cortex.services.presentation.erasing import about_a_day
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import Calendar

ZONE = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(ZONE)
TWELVE_HOURS = Calendar(ZONE, hours24=False)
NOW = datetime(2026, 12, 22, 15, 28, tzinfo=ZONE)
NARROW = (480, 500)
FILE = "Cortex days 2026-12-22.csv"

Reports = tuple[SessionReport, ...]


def scenes() -> Iterator[Scene]:
    for name, document in documents("days").items():
        days = DaysView.model_validate(document)
        yield _view(f"all days, {name}", _list, days)
        yield _view(f"all days, {name}, narrow", _list, days, NARROW)
    week = DaysView.model_validate(documents("days")["some days"])
    for macs in ("one Mac", "three Macs", "eight Macs"):
        yield _view(f"all days, {macs}", _list, _on(week, macs))
    by_twelve = compose_days(ORDINARY, TWELVE_HOURS, limit=4)
    yield _view("all days, by twelve hours, narrow", _list, by_twelve, NARROW, calendar=TWELVE_HOURS)
    early = _season(TWELVE_HOURS, 12, begins=6, ends=20)
    yield _view("all days, from early to late, narrow", _list, early, DaysPage.LEAST, calendar=TWELVE_HOURS)
    yield _view("all days, from early till night", _list, _season(CALENDAR, 5, begins=6, ends=23))
    yield _view("all days, further down, with the keyboard", _further_down, _season(CALENDAR, 40))
    yield _view("all days, while others look on", _list, week, told="screen shared")
    yield _view("all days, nothing yet", _list, DaysView())
    yield _view("all days, no answer", _list, None)
    yield _view("all days, no answer for earlier ones", _list, week, lost=True)
    yield _view("all days, asked again", _asked_again)
    yield _view("all days, Cortex stopped", _stopped, week)
    yield _view("all days, before Cortex runs", _stopped, None)

    yield _view("all days, which file", _file, week)
    yield _view("all days, which file, narrow", _file, week, NARROW)
    yield _view("all days, saved", _file, week, outcome="")
    yield _view("all days, not saved, narrow", _file, week, NARROW, outcome="There is no room left on the disk.")
    yield _view("all days, perhaps saved, narrow", _file, week, NARROW, outcome=None, chosen=True)

    today, monday, friday = "2026-12-22", "2026-12-21", "2026-12-18"
    yield _view("one day, today", _day, week, today, TODAY)
    yield _view("one day, today, narrow", _day, week, today, TODAY, NARROW)
    for name in ("paused", "screen shared"):
        yield _view(f"one day, {name}", _day, week, today, TODAY, told=name)
    yield _view("one day, Cortex stopped", _stopped, week, today)
    yield _view("one day, all of it elsewhere", _day, week, "2026-12-17", ())
    yield _view("one day, nothing else kept", _day, week, monday, ())
    yield _view("one day, a part cannot be read", _day, week, monday, EVENTFUL[:1], unreadable=1)
    yield _view("one day, only counted", _day, week, friday, COUNTED)
    yield _view("one day, all that can happen", _day, week, monday, EVENTFUL)
    yield _view("one day, by twelve hours", _day, by_twelve, monday, EVENTFUL, calendar=TWELVE_HOURS)
    for language, words in (("long", LONG), ("Chinese", CHINESE)):
        for size, how in ((DaysPage.SIZE, ""), (NARROW, ", narrow")):
            yield _view(f"one day, {language} words{how}", _day, week, monday, _saying(words), size)
    yield _view("one day, unreadable", _day, week, monday, None)

    yield _view("one day, before it is erased", _erased, week, monday, EVENTFUL[1:])
    yield _view("one day, before it is erased, narrow", _erased, week, monday, EVENTFUL, NARROW)
    yield _view("one day, being erased", _erased, week, monday, EVENTFUL[1:], came="nothing yet")
    yield _view("one day, erased", _erased, week, monday, EVENTFUL, came=_BACK)
    yield _view("one day, erased, narrow", _erased, week, monday, EVENTFUL, NARROW, came=_BACK)
    yield _view("one day, not erased", _erased, week, monday, EVENTFUL[1:], came="trouble")
    yield _view("today, erased", _erased, week, today, TODAY, came="")


_BACK = "Mac Studio erases it as soon as it is back."
_ERASING = about_a_day(
    is_today=False, goal_stays=False, others=["Mac Studio"], copies=True, then=[_BACK]
)


def _view(name: str, build: Callable[..., QWidget], *args: object, **more: object) -> Scene:
    return Scene(name, partial(build, *args, **more), view=True)


# -- what this Mac has kept -------------------------------------------------


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


def session(
    start: datetime, end: datetime, goal: str = "", suggestions: Sequence[SuggestionRecord] = (),
    breaks: Sequence[BreakRecord] = (),
) -> SessionReport:
    return SessionReport(
        session_id=f"{start:%d%H%M}", start_time=start, end_time=end,
        duration_seconds=(end - start).total_seconds(), goal_title=goal or None,
        suggestions=list(suggestions), interventions_triggered=len(suggestions),
        break_records=list(breaks), breaks_taken=len(breaks),
    )


def suggestion(at: datetime, title: str, became: str | None, said: str = "") -> SuggestionRecord:
    return SuggestionRecord.model_validate(
        {"id": f"{at:%H%M}", "at": at, "title": title, "became": became, "said": said}
    )


def breathing(at: datetime, minutes: int = 5, *, completed: bool = True) -> BreakRecord:
    return BreakRecord(started_at=at, duration_seconds=60 * minutes, completed=completed)


TODAY: Reports = (
    session(at(22, 8, 32), at(22, 10, 15), "answer the reviewers", [
        suggestion(at(22, 8, 49), "The same error for eight minutes", "kept", "One tab opened, one file shown."),
    ]),
    session(at(22, 10, 28), at(22, 10, 55), "answer the reviewers"),
    session(at(22, 13, 58), at(22, 15, 27), "finish the failing parser test", [
        suggestion(at(22, 14, 29), "Eight pages in four minutes", "turned_down"),
    ], [breathing(at(22, 14, 50))]),
)
EVENTFUL: Reports = (
    session(at(21, 8, 40), at(21, 11, 30), "write chapter two", [
        suggestion(
            at(21, 9, 2), "The same error for eight minutes", "undone",
            "Undone, except one tab.",
        ),
        suggestion(at(21, 9, 41), "Three failed attempts at Two Sum", "failed"),
        suggestion(at(21, 10, 30), "Twenty minutes of videos", "run_out"),
        suggestion(at(21, 11, 12), "Eight pages in four minutes", None),
    ], [breathing(at(21, 10, 5), 2, completed=False)]),
    # A break was offered as well, and nobody has breathed.
    session(at(21, 11, 55), at(21, 14, 55)).model_copy(update={"breaks_recommended": 1}),
)
COUNTED: Reports = (
    session(at(18, 8, 40), at(18, 16, 45), "finish the talk").model_copy(
        update={"interventions_triggered": 3, "interventions_accepted": 2, "breaks_taken": 1}
    ),
)


def _saying(words: str) -> Reports:
    return (
        session(at(21, 8, 40), at(21, 11, 30), words, [suggestion(at(21, 9, 2), words, "kept")]),
        session(at(21, 11, 55), at(21, 14, 55), f"{words}, part two"),
    )


def _with_rings(days: DaysView, date: str, reports: Reports) -> DaysView:
    """The line of that day has a ring wherever its reports say that Cortex spoke."""

    def ringed(day: PastDay) -> PastDay:
        here = next(index for index, lane in enumerate(day.table.lanes) if lane.here)
        spoke = [one.at for report in reports for one in report.suggestions]
        spoke += [report.end_time - timedelta(minutes=25) for report in reports if report.breaks_recommended]
        marks = [mark for mark in day.table.marks if mark.lane != here]
        marks += [Mark(lane=here, at=round(at.timestamp() * 1000)) for at in spoke]
        return day.model_copy(update={"table": day.table.model_copy(update={"marks": tuple(marks)})})

    return days.model_copy(update={"days": tuple(ringed(day) if day.date == date else day for day in days.days)})


def _on(days: DaysView, macs: str) -> DaysView:
    """The same days, with as many Macs."""

    names = (
        "MacBook Pro", "Mac Studio", "Mac mini", "The one in the lab", "iMac", "Old MacBook",
        "Mac Pro", "At home",
    )[: {"one Mac": 1, "three Macs": 3}.get(macs)]

    def there(day: PastDay) -> PastDay:
        table = day.table.model_copy(update={
            "lanes": tuple(Lane(label=name, here=index == 0) for index, name in enumerate(names)),
            "strokes": tuple(
                Stroke(lane=index * 2 % len(names), start=stroke.start, end=stroke.end)
                for index, stroke in enumerate(day.table.strokes)
            ),
            "underlined": (),
        })
        return day.model_copy(update={"table": table})

    return days.model_copy(update={"days": tuple(there(day) for day in days.days)})


def _season(calendar: Calendar, many: int, *, begins: int = 9, ends: int = 17) -> DaysView:
    """Ordinary days, one that has begun early and one that has ended late."""

    def moment(ago: int, hour: int, minute: int) -> int:
        return round((NOW.replace(hour=hour, minute=minute) - timedelta(days=ago)).timestamp() * 1000)

    stays = [
        stay for ago in range(1, many + 1) for stay in (
            Stay("book", moment(ago, begins if ago == 2 else 9, 10), moment(ago, 11 + ago % 2, 50)),
            Stay("studio" if ago % 3 else "book", moment(ago, 13, 5 * ago % 60), moment(ago, ends if ago == 3 else 17, 0)),
        )
    ]
    return compose_days(replace(ORDINARY, stays=stays, now=moment(0, 8, 0)), calendar, limit=many)


# -- the page ---------------------------------------------------------------


def _window(
    days: DaysView | None, size: tuple[int, int] = DaysPage.SIZE, told: str = "",
    calendar: Calendar = CALENDAR, *, answers_dates: bool = True, stopped: bool = False,
) -> tuple[AppWindow, DaysPage]:
    """The page in a window, and somebody who has these days and no others. ``told`` is the
    name of a document of the day."""

    window = AppWindow("Gallery", size, DaysPage.LEAST)
    page = DaysPage(
        calendar=lambda: calendar, clock=lambda: round(NOW.timestamp() * 1000), where=lambda *_: FILE
    )

    def answer(before: str) -> None:
        if days is not None and (answers_dates or not before):
            page.apply_days(DaysView() if before else days)

    page.days_wanted.connect(answer)
    Column(window).put(page, takes_the_rest=True)
    page.apply_away(STOPPED if stopped and days is None else None)
    window.show()
    _look()
    if told:
        page.apply_day(DayView.model_validate(documents("day")[told]))
    if stopped:
        page.apply_away(STOPPED)
    _wait_in_vain(page)
    return window, page


def _look() -> None:
    """Until the window is on the screen, and somebody has seen that."""

    for _ in range(4):
        QApplication.processEvents()


def _wait_in_vain(page: DaysPage) -> None:
    for waiting in page.findChildren(Waiting):
        waiting.give_up()


def _list(
    days: DaysView | None, size: tuple[int, int] = DaysPage.SIZE, told: str = "", *, lost: bool = False,
    calendar: Calendar = CALENDAR,
) -> QWidget:
    """``lost``: nobody answers when the page asks for more. Without days nobody ever has."""

    return _window(days, size, told, calendar, answers_dates=not lost)[0]


def _asked_again() -> QWidget:
    window, page = _window(None)
    page.list.why.button.click()
    return window


def _further_down(days: DaysView) -> QWidget:
    window, page = _window(days)
    page.list.days.go_to(days.days[20].date)
    window.activateWindow()
    give_keyboard(page.list.days, by_key=True)
    return window


def _stopped(days: DaysView | None, date: str = "") -> QWidget:
    window, page = _window(days, answers_dates=False, stopped=True)
    page.open_day(date)
    return window


def _file(
    days: DaysView, size: tuple[int, int] = DaysPage.SIZE, *, outcome: str | None = None, chosen: bool = False
) -> QWidget:
    """Somebody wants a file. What came of it is the ``outcome``, if anybody has said so.
    Unless a kind is ``chosen``, the question for it is open."""

    window, page = _window(days, size)
    if not chosen and outcome is None:
        page.list.foot.export.open()
        return window
    page.list.foot.export.answered.emit("csv")
    _wait_in_vain(page)
    if outcome is not None:
        page.apply_export(FILE, outcome)
    return window


def _day(
    days: DaysView, date: str, reports: Reports | None, size: tuple[int, int] = DaysPage.SIZE,
    *, told: str = "", calendar: Calendar = CALENDAR, unreadable: int = 0,
) -> QWidget:
    """Somebody has opened a day. Without ``reports`` they cannot be read."""

    window, page = _window(_with_rings(days, date, reports or ()), size, told, calendar)
    page.open_day(date)
    page.apply_day_report(date, reports, unreadable=unreadable, erasing=_ERASING)
    return window


def _erased(
    days: DaysView, date: str, reports: Reports, size: tuple[int, int] = DaysPage.SIZE,
    *, came: str | None = None,
) -> QWidget:  # fmt: skip
    """Somebody wants it gone. Unless something ``came`` of that, the question is still open."""

    window = _day(days, date, reports, size)
    page = window.findChild(DaysPage)
    assert isinstance(page, DaysPage)
    asked = page.day.erase.ask
    asked.open()
    _look()
    if came is None:
        return window
    asked.close_question()
    asked.answered.emit(True)
    asked.button.notice()
    if came == "trouble":
        page.apply_erased(date, trouble="Something is just being changed. Try again in a moment.")
    elif came != "nothing yet":
        left = days.model_copy(update={"days": tuple(day for day in days.days if day.date != date)})
        page.days_wanted.disconnect()
        page.days_wanted.connect(lambda _: page.apply_days(left))
        page.apply_erased(date, [came] if came else [])
    return window
