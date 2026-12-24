"""Everything this Mac has kept of all days, for a file.

Cortex tells the sessions of one day at a time. So it is asked for the days, the latest first,
and for what each of them was made of, one question after the other. The file is written once
everything is there, and has the first day at the top.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import QObject, Signal

from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.views.days import export
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.libs.schemas.realtime import DaysRequest, SessionsReply, SessionsRequest
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import DaysView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.presentation.words import LOOKED_ON, Calendar

_NO_ANSWER: Final = "Cortex didn’t answer."
_ALL_DAMAGED: Final = "Cortex couldn’t read what it has kept."


@dataclass(slots=True)
class _File:
    """One that is being got together."""

    path: str
    kind: export.Kind
    left: list[str] = field(default_factory=list)
    """Days whose sessions nobody has asked for yet."""
    before: str | None = None
    """Where the days before those begin, if there are any."""
    days: list[tuple[SessionReport, ...]] = field(default_factory=list)
    incomplete: bool = False


class Export(QObject):
    """``done`` has the path, why there is no file, and whether something is missing in it."""

    done = Signal(str, str, bool)

    def __init__(
        self, cortex: Presenter, errands: Errands, calendar: Callable[[], Calendar], parent: QObject
    ) -> None:
        super().__init__(parent)
        self._cortex, self._errands, self._calendar = cortex, errands, calendar
        self._now: _File | None = None

    def save(self, path: str, kind: export.Kind) -> None:
        """Begin. One that is still being got together is given up for it."""

        self._now = file = _File(path, kind)
        self._ask_for_days(file)

    def _ask_for_days(self, file: _File) -> None:
        self._cortex.ask(
            MessageType.REQUEST_DAYS, DaysRequest(before=file.before), DaysView,
            partial(self._take_days, file),
        )

    def _take_days(self, file: _File, view: DaysView | None) -> None:
        if view is None:
            self._give_up(file, _NO_ANSWER)
            return
        file.left, file.before = [day.date for day in view.days], view.before
        self._go_on(file)

    def _go_on(self, file: _File) -> None:
        if file is not self._now:
            return
        if file.left:
            self._cortex.ask(
                MessageType.REQUEST_SESSIONS, SessionsRequest(day=file.left.pop(0)), SessionsReply,
                partial(self._take_sessions, file),
            )
        elif file.before:
            self._ask_for_days(file)
        else:
            self._write(file)

    def _take_sessions(self, file: _File, reply: SessionsReply | None) -> None:
        if reply is None:
            self._give_up(file, _NO_ANSWER)
        elif reply.withheld:
            self._give_up(file, LOOKED_ON[0])
        else:
            file.days.append(tuple(reply.sessions))
            file.incomplete = file.incomplete or bool(reply.error or reply.unreadable)
            self._go_on(file)

    def _write(self, file: _File) -> None:
        reports = [report for day in reversed(file.days) for report in day]
        if file.incomplete and not reports:
            self._give_up(file, _ALL_DAMAGED)
            return
        self._errands.run(
            self, partial(export.save, Path(file.path), file.kind, reports, self._calendar()),
            lambda _: self.done.emit(file.path, "", file.incomplete),
            lambda error: self._give_up(file, export.why_not(error)),
        )

    def _give_up(self, file: _File, why: str) -> None:
        if file is self._now:
            self._now = None
        self.done.emit(file.path, why, False)


__all__ = ["Export"]
