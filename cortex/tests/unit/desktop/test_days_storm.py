"""The place "Days" when everything happens at once: it hides what it must, it never leaves
anybody without a word, and when it is calm again it shows what a page shows that was opened
just now."""

from __future__ import annotations

from datetime import timedelta
from random import Random
from typing import Any, get_args

import pytest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.days.finding import FindingLine
from cortex.apps.desktop_shell.views.now import Running
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import DaysView
from cortex.services.presentation.facts import MacLane
from cortex.services.presentation.words import LOOKED_ON
from cortex.tests.support.desktop import pump
from cortex.tests.unit.desktop.days_daemon import FIRST, FOUND, KEPT, Daemon, moment
from cortex.tests.unit.desktop.days_life import Life, report

PRIVATE = ("MacBook", "Mac Studio", "error", "goal of", "deepest", "in one piece")


class Storm:
    """One story after another, and what has to be true after every step of it."""

    def __init__(self, seed: int) -> None:
        self.random = Random(seed)
        daemon = Daemon.with_days(self.random.choice([0, 1, 5, 40]), eventful=True)
        daemon.macs = (*daemon.macs, MacLane("studio", "Mac Studio"))
        self.life = Life(daemon)
        self.life.page.finding_pressed.connect(daemon.hear)
        self.answers: list[DaysView] = []
        """Composed already, and on their way."""
        self.today = FIRST
        self.rev = 1
        self.found = 0
        self.running = True

    def kept(self, day: str) -> tuple[SessionReport, ...]:
        """What this Mac knows of a day never changes here, but on some days it is nothing."""

        return () if day.endswith("1") else (report(f"goal of {day}", day=day),)

    # -- what can happen ---------------------------------------------------

    def shows(self) -> None:
        self.life.window.show()

    def hides(self) -> None:
        self.life.window.hide()

    def is_told_the_day(self) -> None:
        self.rev += self.random.choice([0, 1, 1, 1])
        self.life.page.apply_day(self.life.daemon.day(self.rev, now=self.life.now))

    def others_come_or_go(self) -> None:
        self.life.daemon.watched = not self.life.daemon.watched
        self.rev += 1
        self.is_told_the_day()

    def composes(self) -> None:
        if self.life.questions:
            self.answers.append(self.life.daemon.answer(self.life.questions.pop(0), now=self.life.now))

    def is_told_days(self) -> None:
        self.composes()
        if self.answers:
            answer = self.answers.pop(self.random.randrange(len(self.answers)))
            for _ in range(self.random.choice([0, 1, 1, 1, 2])):
                self.life.page.apply_days(answer)

    def is_told_a_report(self) -> None:
        if self.life.reports:
            day = self.life.reports.pop(self.random.randrange(len(self.life.reports)))
            failed = self.random.random() < 0.3
            self.life.page.apply_day_report(
                day, None if failed else self.kept(day), "OSError" if failed else "",
                unreadable=self.random.choice([0, 0, 1]),
            )

    def notices_the_wait(self) -> None:
        if self.life.waiting:
            self.life.takes_long()

    def gives_up(self) -> None:
        if self.life.waiting:
            self.life.never_answers()

    def opens(self) -> None:
        if self.life.dates:
            self.life.page.open_day(self.random.choice(self.life.dates))

    def closes(self) -> None:
        self.life.page.close_day()

    def scrolls(self) -> None:
        bar = self.life.page.list.page.verticalScrollBar()
        bar.setValue(self.random.randrange(bar.maximum() + 1))

    def tries_again(self) -> None:
        for why in (self.life.page.day.why, self.life.page.list.why):
            if why.isVisible() and why.button.isVisible():
                why.button.click()

    def presses_the_finding(self) -> None:
        line = self.life.page.list.finding
        button = self.random.choice([line.act, line.close_it])
        if button.isVisible():
            button.click()

    def runs_or_not(self) -> None:
        now: Running = self.random.choice(get_args(Running))
        self.running = now == "running"
        self.life.page.apply_running(now)

    def works(self) -> None:
        days = self.life.daemon.days
        days[self.today] = min(23, days.get(self.today, 10) + 1)

    def sleeps(self) -> None:
        self.today += timedelta(days=1)
        self.life.now = moment(self.today, 9, 30)

    def erases(self) -> None:
        """That is done at another place of the window."""

        self.hides()
        pump()
        for day in list(self.life.daemon.days):
            if self.random.random() < 0.4:
                del self.life.daemon.days[day]
        self.shows()

    def finds(self) -> None:
        """Always something else: what somebody has read is told again only weeks later."""

        daemon = self.life.daemon
        finding, daemon.quiet = self.random.choice([(None, None), (None, (9, 11)), (FOUND, None), (KEPT, (9, 11))])
        self.found += 1
        daemon.finding = finding and finding.model_copy(update={"id": f"{finding.id}, {self.found}"})

    def goes_on(self) -> str:
        often = [self.is_told_days, self.is_told_a_report, self.opens, self.is_told_the_day, self.shows]
        rarely = [
            self.hides, self.others_come_or_go, self.others_come_or_go, self.composes, self.notices_the_wait,
            self.gives_up, self.closes, self.scrolls, self.tries_again, self.presses_the_finding,
            self.runs_or_not, self.works, self.sleeps, self.erases, self.finds,
        ]
        what = self.random.choice(often * 3 + rarely)
        what()
        return what.__name__

    # -- what has to be true -----------------------------------------------

    def holds(self) -> None:
        page, watched = self.life.page, self.life.page._days.watched
        dates = self.life.dates
        assert dates == sorted(set(dates), reverse=True)
        if not self.life.window.isVisible():
            return
        said = " ".join(everything_in(page))
        if watched:
            assert not [word for word in PRIVATE if word in said], said
        waits = bool(self.life.waiting)
        assert self.running or waits is any(part.on for part in page.list.foot.findChildren(Waiting))
        if self.life.is_open:
            told, why = page.day.chapters.isVisible(), page.day.why.title.text()
            assert told != bool(why) or (not told and waits), "an open day has one thing to say"
            assert watched == (why == LOOKED_ON[0])
        elif not dates:
            why = page.list.why.title.text()
            assert why or waits, "no days, and not a word"
        assert waits or "One moment." not in said
        line = page.list.finding
        (wait,) = line.findChildren(Waiting)
        assert line.act.busy is line.close_it.busy is wait.on

    def answers_everything(self) -> None:
        self.life.answer()
        for day in self.life.reports:
            self.life.page.apply_day_report(day, self.kept(day))
        self.life.reports.clear()
        pump()

    def calms_down(self) -> None:
        """Cortex runs, nobody looks on, what is on its way arrives, and everything that is asked
        from now on is answered. Two more minutes go by, and somebody presses "Try again" where
        that is offered. Nobody has left the page."""

        life = self.life
        self.running, life.daemon.watched = True, False
        life.page.apply_running("running")
        self.shows()
        pump()
        for answer in self.answers:
            life.page.apply_days(answer)
        self.answers.clear()
        self.answers_everything()
        self.gives_up()
        for _ in range(2):
            self.rev += 1
            self.is_told_the_day()
            self.answers_everything()
            self.tries_again()
            self.answers_everything()

    def comes_again(self) -> None:
        self.hides()
        pump()
        self.shows()
        pump()
        self.answers_everything()

    def is_right(self, *, visited: bool) -> None:
        """It shows what somebody sees who comes just now. Whoever has stayed all the time sees
        that of the last days, as far back as the document of the day goes."""

        life, fresh = self.life, Life(self.life.daemon)
        fresh.now = life.now
        fresh.opened().tell_day()
        assert not life.waiting
        mine, theirs, many = shown_by(life), shown_by(fresh), min(len(life.dates), len(fresh.dates))
        if visited:
            assert mine == theirs
            assert days_in(life)[:many] == days_in(fresh)[:many]
            assert many or life.dates == fresh.dates == []
        else:
            week = life.daemon.day(now=life.now).week
            since = week[0].date if week else life.daemon.day(now=life.now).day
            assert life.is_open or mine["said"] == theirs["said"]
            assert outlines_in(life, since) == outlines_in(fresh, since)
        if life.is_open:
            opened = life.page.day.opened
            goals = [part.shows[0].goal for part in life.page.day.chapters.parts]
            assert not life.page.day.why.isVisible()
            assert (f"goal of {opened}" in goals) == bool(self.kept(opened))
        fresh.window.close()
        fresh.window.deleteLater()


def everything_in(page: QWidget) -> list[str]:
    """What the parts say that can be seen: in letters, aloud, and beside the pointer."""

    found = []
    for part in page.findChildren(QWidget):
        if part.isVisible():
            text = getattr(part, "text", None)
            found += [part.accessibleName(), part.toolTip(), text() if callable(text) else ""]
    return [str(one) for one in found if one]


def days_in(life: Life) -> list[Any]:
    return [
        (row.day.label, row.day.total, row.day.table.lanes, row.day.table.underlined,
         [(stroke.start, stroke.end, stroke.weight) for stroke in row.day.table.strokes])
        for row in life.page.list.days.rows
    ]


def outlines_in(life: Life, since: str) -> list[Any]:
    """How deep the work of the last minutes was is settled only later."""

    return [
        (row.day.label, row.day.total, [(stroke.start, stroke.end) for stroke in row.day.table.strokes])
        for row in life.page.list.days.rows if row.day.date >= since
    ]


def shown_by(life: Life) -> dict[str, Any]:
    page = life.page
    line: FindingLine = page.list.finding
    return {
        "finding": "" if line.isHidden() else line.title.text(),
        "in ink": [tick.label for tick in page.list.head._quiet],
        "said": "" if page.list.why.isHidden() else page.list.why.title.text(),
    }


@pytest.mark.parametrize("seed", range(60))
def test_whatever_happens(seed: int) -> None:
    storm, story = Storm(seed), []
    for _ in range(3):
        for _ in range(25):
            story.append(storm.goes_on())
            pump(2)
            try:
                storm.holds()
            except AssertionError as error:
                raise AssertionError(f"{error} after {story[-12:]}") from error
        storm.calms_down()
        try:
            storm.is_right(visited=False)
            storm.comes_again()
            storm.is_right(visited=True)
        except AssertionError as error:
            raise AssertionError(f"{error} after {story[-25:]}") from error
