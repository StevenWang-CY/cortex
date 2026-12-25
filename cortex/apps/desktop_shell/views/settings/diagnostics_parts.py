"""What the page "Diagnostics" is put together from: what is needed, what happened, a report."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtGui import QGuiApplication, QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import NEVER
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.quoted import Quoted
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings import health
from cortex.apps.desktop_shell.views.settings.health import FORM, Health, System
from cortex.apps.desktop_shell.views.settings.leaf import CopyButton, Paragraph, Section, on_off
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.libs.schemas.realtime import Happened


class Needs(Section):
    """What Cortex cannot do without, and whether it is there. What nobody can tell is not listed."""

    def __init__(self) -> None:
        super().__init__("What it needs")
        self.stored = Row("Storage", MOMENT)
        self.programs = Row("Browser and editor", MOMENT)
        self.macs = Row("Your Macs")
        rows = QWidget()
        listed = Column(rows)
        for row in (self.stored, self.programs, self.macs):
            listed.put(row)
        self.add(rows, gap=6)

    def show_health(self, now: Health) -> None:
        update, macs = now.update, health.macs_line(now.macs)
        self.stored.set_help(MOMENT if update is None else health.stored_line(update))
        self.programs.set_help(MOMENT if update is None else health.programs_line(now.programs))
        if macs:
            self.macs.set_help(macs)
        # That none is connected is the first line of the page already.
        present(self.programs, update is None or bool(now.programs))
        present(self.macs, bool(macs))
        present(self, now.awake or update is not None)


class Events(Section):
    """The last things that happened, the latest first."""

    MOST: Final = 8

    def __init__(self) -> None:
        super().__init__("What happened")
        self.rows: list[_Event] = []
        whole = QWidget()
        self._listed = Column(whole)
        self.add(whole, gap=6)

    def show_events(self, events: Sequence[Happened], when: Callable[[int], str]) -> None:
        """A row stays as long as what it tells."""

        last = [(event.at, event.text) for event in events[: self.MOST]]
        if [row.told for row in self.rows] != last:
            before, self.rows = self.rows, []
            for told in last:
                row = next((row for row in before if row.told == told), None)
                if row is not None:
                    before.remove(row)
                self.rows.append(row or _Event(told))
            for gone in before:
                gone.hide()
                gone.deleteLater()
            self._listed.set_parts(self.rows)
        for row in self.rows:
            row.when.setText(when(row.told[0]))
        present(self, bool(self.rows))


class _Event(Row):
    def __init__(self, told: tuple[int, str]) -> None:
        self.told = told
        self.when = Text("", "hour", "ink_3")
        super().__init__(told[1], "", self.when)


class Report(Section):
    """What Cortex says about itself, for somebody who asks for help.

    It stands in full view before it goes anywhere, and goes only where the person takes it: onto
    the clipboard, and from there into the form.
    """

    page_wanted = Signal(str)
    log_wanted = Signal()
    licences_wanted = Signal()

    def __init__(self, store: Store, system: System, facts: Callable[[], str]) -> None:
        super().__init__("If something is wrong")
        self._tell = facts
        self._told = ""
        self.begin, self.log = Button("Report a problem"), Button("Show the log")
        self.licences = Button("Licences")
        self.copy = CopyButton("Copy a report", facts)
        self.send, self.leave = Button("Open the form", "main"), Button(NEVER)
        self.begin.clicked.connect(lambda: self.open(True))
        self.log.clicked.connect(self.log_wanted)
        self.licences.clicked.connect(self.licences_wanted)
        self.send.clicked.connect(self._send)
        self.leave.clicked.connect(lambda: self.open(False))
        self.facts = Quoted()
        self.sent = LiveText("", "body", "ink", aloud=True)
        self._closed, self._opened = _bar(self.begin, self.copy, self.log), QWidget()
        column = Column(self._opened)
        column.put(Paragraph(
            "This goes onto the clipboard, and a form opens in your browser. Paste it there."
        ))
        column.put(self.facts, SNUG)
        column.put(_bar(self.send, self.leave), BLOCK)
        self.louder = on_off(
            store, "verbose", "Write more into the log",
            "Switch it on, do it again, and switch it off.",
        )
        self.add(self.louder, gap=6)
        self.add(self._closed, gap=BLOCK)
        self.add(self.sent, gap=SNUG)
        self.add(self._opened, gap=BLOCK)
        this_one = Text(f"Cortex {system.cortex}, {system.line}", "body", "ink_3")
        self.add(_bar(this_one, self.licences), gap=BLOCK)
        present(self._opened, False)

    def open(self, wanted: bool) -> None:
        """Show what a report would say now. While somebody reads it, it does not change."""

        if wanted:
            self._told = self._tell()
            self.facts.quote(self._told)
        by_key = is_by_key(self.window().focusWidget())
        self._turn(wanted)
        give_keyboard(self.send if wanted else self.begin, by_key=by_key)

    def _turn(self, opened: bool) -> None:
        self.sent.tell("")
        present(self._opened, opened)
        present(self._closed, not opened)

    def _send(self) -> None:
        QGuiApplication.clipboard().setText(self._told)
        self.open(False)
        self.sent.tell("It is on the clipboard. Paste it into the form.")
        self.page_wanted.emit(FORM)

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Whoever comes back another time is told how it is then."""

        super().hideEvent(event)
        if not event.spontaneous():
            self._turn(False)


def _bar(*parts: QWidget) -> QWidget:
    whole = QWidget()
    bar = Bar(whole)
    for part in parts:
        bar.put(part)
    return whole


__all__ = ["Events", "Needs", "Report"]
