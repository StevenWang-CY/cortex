"""Interruptions: how often Cortex speaks, when it never does, and about what."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Beside, Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.settings.found import Found
from cortex.apps.desktop_shell.views.settings.hour import HOW
from cortex.apps.desktop_shell.views.settings.leaf import (
    Leaf,
    Reason,
    Section,
    Setting,
    Told,
    follow,
    on_off,
    one_of,
)
from cortex.apps.desktop_shell.views.settings.quiet_hours import QuietHours
from cortex.apps.desktop_shell.views.settings.speaking import MOST, REASONS, first_line, in_an_hour
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.settings.week import Week, in_short, in_words, week_of
from cortex.services.noticing.rules import Name
from cortex.services.presentation.words import Calendar


class InterruptionsPage(Leaf):
    """While suggestions are off, their switch is all there is: nothing else would change anything.

    ``let_go`` brings a ``FindingAct``: hours that are quiet because of a finding are to be as
    before.
    """

    let_go = Signal(object)

    def __init__(self, store: Store, *, calendar: Callable[[], Calendar]) -> None:
        super().__init__()
        self._store = store
        self._calendar = calendar
        self._wiped: Week = {}
        """What was cleared last, as long as nothing else was drawn since."""
        self._pressed = ""
        """Which of the reasons was switched last."""
        often, week, breaks, reasons = _often(store), self._week(), self._breaks(), self._reasons()
        self._only_if_on: tuple[QWidget, ...] = (often, week, breaks, reasons)
        self.add(on_off(store, "suggestions", "Suggestions"))
        self.add(often, 0)
        for section in (week, breaks, reasons):
            self.add(section)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _follow(self) -> None:
        now = self._store.now
        line, about = first_line(now)
        self.first_line.tell(line)
        self.about.setText(about)
        for part in self._only_if_on:
            self.have(part, now.suggestions)
        self.have(self._after, now.breaks)
        # Without Cortex nobody could let go of them.
        self.have(self.found, self.found.hours is not None and self._store.running is not False)

    # -- the week -----------------------------------------------------------

    def _week(self) -> Section:
        whole = Section("Quiet hours", "Draw over the hours in which nothing is said.")
        self.quiet_hours = QuietHours({}, calendar=self._calendar)
        self.quiet_hours.changed.connect(lambda week: self._change_week(week, wiped={}))
        self.how = Text("", "small", "ink_3")
        self.quiet_hours.by_keyboard.connect(lambda by_key: self.how.setText(HOW if by_key else ""))
        self.said = LiveText("", "body", "ink_2")
        self.wipe = Button("Clear")
        self.wipe.set_about("Quiet hours")
        self.wipe.clicked.connect(self._wipe_or_put_back)
        self.week_trouble = Reason()
        self.found = Found(self._calendar)
        self.found.let_go.connect(self.let_go)
        under = QWidget()
        # The button stands on the first line of the words, whose letters stand higher in it.
        words = Column(top=self.wipe.baseline - self.said.baseline)
        words.put(self.said)
        Beside(under, words, self.wipe, line=self.wipe.baseline)
        for part, gap in (
            (self.quiet_hours, SNUG), (self.how, HAIR), (under, 2), (self.week_trouble, 2),
            (self.found, SNUG),
        ):
            whole.add(part, gap=gap)
        follow(
            whole, self._store, "quiet_hours", lambda _: self._show_week(),
            lambda why, pressed: self.week_trouble.give(why, in_view=pressed),
        )
        return whole

    def _wipe_or_put_back(self) -> None:
        week = week_of(self._store.now.quiet_hours)
        if week:
            self._change_week({}, wiped=week)
        else:
            self._change_week(self._wiped, wiped={})

    def _change_week(self, week: Week, *, wiped: Week) -> None:
        self._wiped = wiped
        self._store.change("quiet_hours", week)

    def _show_week(self) -> None:
        week, calendar = week_of(self._store.now.quiet_hours), self._calendar()
        self.quiet_hours.show_week(week)
        short, whole = in_short(week, calendar), in_words(week, calendar)
        self.said.tell(short or "None. Any hour is fine.", whole if whole != short else "")
        self.wipe.setText("Clear" if week else "Put them back" if self._wiped else "")

    def apply_quiet(self, hours: tuple[int, int] | None) -> None:
        """The hours that are quiet because of a finding: ``DaysView.quiet``."""

        self.found.show_hours(hours)
        self._follow()

    # -- breaks -------------------------------------------------------------

    def _breaks(self) -> Section:
        whole = Section("Breaks")
        self._after = one_of(
            self._store, "break_after_minutes", "After", question="After how much work",
            answers=[(_minutes(value), value) for value in (25, 50, 90, 120)], says=_minutes,
        )
        whole.add(on_off(
            self._store, "breaks", "Offer a break", "When you have worked for long without one."
        ), self._after, gap=6)
        return whole

    # -- what about ---------------------------------------------------------

    def _reasons(self) -> Section:
        whole = Section("What Cortex speaks about", "Nothing is done before you press.")
        whole.add(*(self._reason(name, title, words) for name, title, words in REASONS), gap=6)
        return whole

    def _reason(self, name: Name, title: str, words: str) -> Told:
        """All four are one setting. Why it did not hold is told in the row that was pressed."""

        switch = Switch()
        switch.clicked.connect(lambda on: self._speak_about(name, on))
        row = Told(title, words, switch, role="row")
        follow(
            row, self._store, "reasons_off", lambda off: switch.setChecked(name not in off),
            lambda why, pressed: row.tell(why if self._pressed == name else "", in_view=pressed),
        )
        return row

    def _speak_about(self, name: Name, on: bool) -> None:
        self._pressed = name
        others = [other for other in self._store.now.reasons_off if other != name]
        self._store.change("reasons_off", (*others, *(() if on else (name,))))


def _often(store: Store) -> Setting:
    return one_of(
        store, "suggestions_an_hour", "At most", "Linked Macs share this.",
        question="How often in an hour",
        answers=[(_an_hour(value), value) for value in (1, 2, 4, MOST)], says=_an_hour,
    )


def _an_hour(value: Any) -> str:
    return f"{in_an_hour(value)} an hour"


def _minutes(value: Any) -> str:
    hours, minutes = divmod(int(value), 60)
    said = [f"{hours} h"] if hours else []
    return " ".join([*said, f"{minutes} min"] if minutes else said)


__all__ = ["InterruptionsPage"]
