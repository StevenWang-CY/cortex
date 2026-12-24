"""What the person has chosen, as this window knows it.

The daemon keeps the settings. A window shows a change at once, sends the daemon only what
was changed, and goes back to what holds if it is refused, or if nobody says anything to it.
While Cortex is not running, a change waits here, if need be until the next start of the app.

There is no Qt in here. What has to outlive the app goes into ``kept``, which comes from
outside: a dictionary in a test, the preferences of this app on a Mac.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Final

from cortex.apps.desktop_shell.mistakes import apart
from cortex.apps.desktop_shell.views.now import Away
from cortex.apps.desktop_shell.views.settings.chosen import NAMES, Chosen, Kept, note, recall, same
from cortex.apps.desktop_shell.views.settings.older import (
    OLDER,
    OWN_SITES,
    older_choices,
    own_sites,
)
from cortex.services.presentation.words import sentence

Letter = dict[str, Any]
"""The payload of a ``SETTINGS_SYNC`` to the daemon."""

MOMENT: Final = "One moment."
"""What a page says while it knows nothing yet. It is no news to anybody."""
NOT_TAKEN: Final = "Cortex has not taken this"
NOT_KEPT: Final = "This can’t be kept until Cortex runs"
_LATE: Final = 5.0
"""Seconds. A report that is older than a change does not know of it. One that comes this
long after it does, and still it says something else."""


@dataclass(frozen=True, slots=True)
class _Asked:
    """A setting that was changed here, and that nobody has confirmed yet."""

    values: tuple[Any, ...]
    """One for each letter that has no answer, the latest last: that one is shown. The answers
    come in the order of the letters."""
    at: float


class Store:
    """One for the whole app. Whoever shows a setting listens to it."""

    def __init__(
        self, kept: Kept | None = None, send: Callable[[Letter], None] | None = None,
        clock: Callable[[], float] = time.monotonic, written: Callable[[], bool] = lambda: True,
    ) -> None:
        """``written`` says whether what was put into ``kept`` is safe there."""

        self._kept: Kept = {} if kept is None else kept
        self._send = send or (lambda letter: None)
        self._clock = clock
        self._written = written
        self._listeners: list[Callable[[], None]] = []
        self._refused: dict[str, str] = {}
        self._troubles: Mapping[str, str] = {}
        self._notes: Mapping[str, str] = {}
        self._running: bool | None = None
        self._away: Away | None = None
        self._holds, waiting = recall(self._kept)
        """What the daemon said last."""
        self._asked = {name: _Asked((value,), 0.0) for name, value in waiting.items()}

    # -- what there is to show ----------------------------------------------

    @property
    def now(self) -> Chosen:
        """What holds, with what was just changed."""

        known = {name: self.value(name) for name in NAMES if name in self._asked or name in self._holds}
        return Chosen(**known)

    def value(self, name: str) -> Any:
        if name in self._asked:
            return self._asked[name].values[-1]
        return self._holds.get(name, getattr(Chosen(), name))

    def why_not(self, name: str) -> str:
        """Why the last change did not hold, or why what is switched on does not work."""

        return self._refused.get(name) or self._troubles.get(name, "")

    def was_refused(self, name: str) -> bool:
        """The reason is an answer to somebody who has just changed it."""

        return name in self._refused

    def asked(self, name: str) -> object | None:
        """What Cortex was asked for and has not answered, another one after each change. Whoever
        has waited for it long enough calls ``give_up``."""

        return self._asked.get(name) if self._running else None

    @property
    def troubles(self) -> Mapping[str, str]:
        """What is switched on and does not work, by name, and why."""

        return self._troubles

    def note(self, name: str) -> str:
        """What there is to say about a setting that holds: since when, and for what."""

        return self._notes.get(name, "")

    @property
    def own_sites(self) -> tuple[str, ...]:
        """The sites that somebody had listed in an older window. Nothing here uses them: they are
        only read out to whoever has listed them, once."""

        return own_sites(self._kept)

    def let_go_of_own_sites(self) -> None:
        self._kept.pop(OWN_SITES, None)

    @property
    def running(self) -> bool | None:
        """Whether Cortex can hear a change now. ``None`` until somebody knows."""

        return self._running

    @property
    def away(self) -> Away | None:
        """In place of all that Cortex cannot say itself just now."""

        return self._away

    def listen(self, heard: Callable[[], None]) -> Callable[[], None]:
        """``heard`` is called whenever something of all this may be different.

        What this returns ends it. A widget hands that to its own ``destroyed``: once it is
        gone, there is nobody left to tell.
        """

        self._listeners.append(heard)

        def end() -> None:
            if heard in self._listeners:
                self._listeners.remove(heard)

        return end

    # -- what the person does -----------------------------------------------

    def change(self, name: str, value: Any) -> None:
        """It counts at once. If it cannot, the daemon says so, and it is as before."""

        if name not in NAMES:
            raise ValueError(f"there is no setting {name}")
        self._refused.pop(name, None)
        if not same(value, self.value(name)):
            before = self._asked.get(name) if self._running else None
            self._asked[name] = _Asked((*(before.values if before else ()), value), self._clock())
            self._note()
            if self._running:
                self._send({"change": {name: value}})
            elif self._running is False and not self._written():
                self._refused[name] = NOT_KEPT
        self._tell()

    def give_up(self, name: str) -> None:
        """Nobody has said anything to the last change, and nobody will."""

        if self._running and self._asked.pop(name, None) is not None:
            self._refused[name] = NOT_TAKEN
            self._note()
            self._tell()

    def put_away(self) -> None:
        """Somebody has read why something did not hold, and has gone elsewhere."""

        if self._refused:
            self._refused.clear()
            self._tell()

    # -- what the daemon says -----------------------------------------------

    def hear(self, report: Mapping[str, Any]) -> None:
        """A ``SETTINGS_SYNC`` from the daemon: ``SettingsReport``."""

        begins, before = not self._running, self._holds
        if begins:
            # What was said about changes that had to wait is over.
            self._refused.clear()
        self._running, self._away = True, None
        self._holds = dict(report.get("settings", {}))
        self._troubles = dict(report.get("troubles", {}))
        self._notes = dict(report.get("notes", {}))
        for name in [*self._refused]:
            # Something else holds now, so that is an old story.
            if not same(before.get(name), self._holds.get(name)):
                del self._refused[name]
        for name, why in report.get("refused", {}).items():
            self._refuse(name, why)
        for name in [*self._asked]:
            self._compare(name, late=not begins and self._clock() - self._asked[name].at > _LATE)
        if begins:
            self._catch_up(nothing_chosen=bool(report.get("nothing_chosen", False)))
        self._note()
        self._tell()

    def _refuse(self, name: str, why: str) -> None:
        """It answers the first letter that has no answer. If there is a later one, somebody has
        changed their mind already, and that one may still hold."""

        asked = self._asked.pop(name, None)
        if asked is not None and asked.values[1:]:
            self._asked[name] = replace(asked, values=asked.values[1:])
        else:
            self._refused[name] = why

    def _compare(self, name: str, *, late: bool) -> None:
        """Whether what was asked for holds now."""

        asked, held = self._asked[name], self._holds.get(name)
        answered = max((at for at, value in enumerate(asked.values, 1) if same(value, held)), default=0)
        if answered == len(asked.values):
            del self._asked[name]
        elif late:
            del self._asked[name]
            self._refused[name] = NOT_TAKEN
        elif answered:
            self._asked[name] = replace(asked, values=asked.values[answered:])

    def find(self) -> None:
        """Cortex is there. What holds it says in a moment, and until then a change still waits."""

        self._running, self._away = None, None
        self._tell()

    def lose(self, away: Away) -> None:
        """Cortex is not there. What is changed now waits."""

        self._running, self._away = False, away
        self._tell()

    def _catch_up(self, *, nothing_chosen: bool) -> None:
        """Say what was chosen while nobody listened, and once what an older window had kept."""

        older = older_choices(self._kept)
        self._asked = {name: _Asked(asked.values[-1:], self._clock()) for name, asked in self._asked.items()}
        letter: Letter = {}
        if self._asked:
            letter["change"] = {name: asked.values[-1] for name, asked in self._asked.items()}
        if nothing_chosen and older:
            letter["older"] = older
        elif not nothing_chosen:
            # It lives in the daemon now. A second copy would come back one day.
            for name in OLDER:
                self._kept.pop(name, None)
        if letter:
            self._send(letter)

    def _tell(self) -> None:
        for heard in list(self._listeners):
            # Somebody who was told before may have taken this one away.
            if heard in self._listeners:
                apart(heard)

    def _note(self) -> None:
        note(self._kept, self._holds, {name: asked.values[-1] for name, asked in self._asked.items()})


def as_said(why: str) -> str:
    """A reason as a sentence of its own. macOS keeps its small letter."""

    whole = sentence(why)
    return f"m{whole[1:]}" if why.startswith("macOS") else whole


__all__ = ["MOMENT", "NOT_KEPT", "NOT_TAKEN", "Chosen", "Letter", "Store", "as_said"]
