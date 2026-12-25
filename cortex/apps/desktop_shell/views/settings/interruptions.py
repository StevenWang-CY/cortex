"""Interruptions: how often Cortex speaks, when it never does, and about what."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Beside, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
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
from cortex.apps.desktop_shell.views.settings.silence import Silenced
from cortex.apps.desktop_shell.views.settings.speaking import MOST, REASONS, first_line, in_an_hour
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.settings.week import Week, in_short, in_words, week_of
from cortex.libs.schemas.views import SpokenView
from cortex.services.noticing.rules import Name
from cortex.services.presentation.words import Calendar

_BREAK: Final = "break"
"""The name that breaks have among the reasons for which Cortex speaks."""
_BREAKS: Final = {"now and then": "Now and then", "every": "Regularly", "never": "Not at all"}
_NOW_AND_THEN: Final = "Once a day, after an hour and a half or more, and again only if you took the first."
_UNDER: Final = 6
"""From a heading to the first line under it."""


class InterruptionsPage(Leaf):
    """While suggestions are off, their switch is all there is: nothing else would change anything.

    ``apply_spoken`` brings a ``SpokenView``: what came of what Cortex has said, and about what it is
    silent for a while. ``speak_again`` tells the ``reason`` of such a silence that is to end.
    """

    speak_again = Signal(str)

    def __init__(self, store: Store, *, calendar: Callable[[], Calendar]) -> None:
        super().__init__()
        self._store = store
        self._calendar = calendar
        self._spoken: SpokenView | None = None
        self.silenced: dict[str, tuple[Told, Silenced]] = {}
        """For everything that Cortex speaks about, its row and what is said there about a silence."""
        self._wiped: Week = {}
        """What was cleared last, as long as nothing else was drawn since."""
        self._pressed = ""
        """Which of the reasons was switched last."""
        self.reasons = self._reasons()
        often, week, breaks = _often(store), self._week(), self._breaks()
        self._only_if_on: tuple[QWidget, ...] = (often, week, breaks, self.reasons)
        self.add(on_off(store, "suggestions", "Suggestions"))
        self.add(often, 0)
        for section in (week, breaks, self.reasons):
            self.add(section)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def apply_spoken(self, view: SpokenView) -> None:
        """An older one says nothing about now."""

        if self._spoken is None or view.rev >= self._spoken.rev:
            self._spoken = view
            self._follow()

    def _follow(self) -> None:
        now = self._store.now
        line, about = first_line(now)
        self.first_line.tell(line)
        self.about.setText(about)
        for part in self._only_if_on:
            self.have(part, now.suggestions)
        self.offered.set_help(_NOW_AND_THEN if now.offer_breaks == "now and then" else "")
        self.have(self._after, now.offer_breaks == "every")
        if self._store.away is not None:
            # Nobody could make it speak again, and it counts its documents anew.
            self._spoken = None
        self.reasons.about.setText(self._spoken.text if self._spoken is not None else "")
        silent = {one.reason: one for one in (self._spoken.silent if self._spoken is not None else ())}
        for reason, (row, silenced) in self.silenced.items():
            on = reason not in now.reasons_off if reason != _BREAK else now.offer_breaks == "now and then"
            silenced.tell(silent.get(reason) if on else None, row.title.text())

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
        self._under = under = QWidget()
        # The button stands on the first line of the words, whose letters stand higher in it.
        words = Column(top=self.wipe.baseline - self.said.baseline)
        words.put(self.said)
        Beside(under, words, self.wipe, line=self.wipe.baseline)
        for part, gap in (
            (self.quiet_hours, SNUG), (self.how, HAIR), (under, 2), (self.week_trouble, 2),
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
        self.said.tell(short or ("Cleared." if self._wiped else ""), whole if whole != short else "")
        self.wipe.setText("Clear" if week else "Put them back" if self._wiped else "")
        present(self._under, bool(week or self._wiped))

    # -- breaks -------------------------------------------------------------

    def _breaks(self) -> Section:
        whole = Section("Breaks")
        self.offered = one_of(
            self._store, "offer_breaks", "Offer a break", question="When to offer a break",
            answers=[(words, value) for value, words in _BREAKS.items()], says=_BREAKS.__getitem__,
        )
        self._after = one_of(
            self._store, "break_after_minutes", "After", question="After how much work",
            answers=[(_minutes(value), value) for value in (25, 50, 90, 120)], says=_minutes,
        )
        self._can_fall_silent(_BREAK, self.offered)
        whole.add(self.offered, self._after, gap=_UNDER)
        return whole

    # -- what about ---------------------------------------------------------

    def _reasons(self) -> Section:
        whole = Section("What Cortex speaks about")
        whole.about.setContentsMargins(0, 0, 0, SNUG - _UNDER)
        whole.add(*(self._reason(name, title, words) for name, title, words in REASONS), gap=_UNDER)
        return whole

    def _reason(self, name: Name, title: str, words: str) -> Told:
        """All four are one setting. Why it did not hold is told in the row that was pressed."""

        switch = Switch()
        switch.clicked.connect(lambda on: self._speak_about(name, on))
        row = Told(title, words, switch)
        follow(
            row, self._store, "reasons_off", lambda off: switch.setChecked(name not in off),
            lambda why, pressed: row.tell(why if self._pressed == name else "", in_view=pressed),
        )
        self._can_fall_silent(name, row)
        return row

    def _can_fall_silent(self, name: str, row: Told) -> None:
        line = Silenced(then=row.target or row)
        line.again.connect(lambda: self.speak_again.emit(name))
        row.put(line)
        self.silenced[name] = row, line

    def _speak_about(self, name: Name, on: bool) -> None:
        self._pressed = name
        others = [other for other in self._store.now.reasons_off if other != name]
        self._store.change("reasons_off", (*others, *(() if on else (name,))))


def _often(store: Store) -> Setting:
    return one_of(
        store, "suggestions_an_hour", "How often", question="How often in an hour, at most",
        answers=[(_an_hour(value), value) for value in (1, 2, 4, MOST)], says=_an_hour,
    )


def _an_hour(value: Any) -> str:
    return f"{in_an_hour(value)} an hour"


def _minutes(value: Any) -> str:
    hours, minutes = divmod(int(value), 60)
    said = [f"{hours} h"] if hours else []
    return " ".join([*said, f"{minutes} min"] if minutes else said)


__all__ = ["InterruptionsPage"]
