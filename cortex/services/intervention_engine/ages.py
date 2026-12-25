"""How long ago something was, whatever somebody does to the clock on the wall meanwhile.

What happens while this process runs is counted from then on by a clock that nobody can
set and that goes on while the Mac sleeps. Only about what an earlier process has written
the wall clock has to be asked, once, because nobody else can tell.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from countermand.coordinator import State

from cortex.application.clock import Clock
from cortex.libs.schemas.intervention_transaction import (
    InterventionRestoreCommand,
    InterventionTransaction,
)

_Event = tuple[str, str]
"""What happened, and a name under which it can have happened only once."""
_ACCEPTED, _ASKED_BACK, _CHANGED = "accepted", "asked back", "changed"


class Ages:
    """Everything in milliseconds."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._began: dict[_Event, int] = {}

    def remember(
        self, transactions: Iterable[InterventionTransaction], *, from_disk: bool = False
    ) -> None:
        """These are the ones that count from now on. All others are forgotten.

        What is new in them has happened just now, unless they come from the disk.
        """

        now, wall = self._now(), self._clock.unix_ms()
        self._began = {
            event: self._began.get(event, now - (_age(event, wall - date) if from_disk else 0))
            for item in transactions
            for event, date in _dates(item)
        }

    def accepted(self, item: InterventionTransaction) -> int:
        """Since every step of it was seen."""

        return self._since(_accepted(item))

    def asked_back(self, undo: InterventionRestoreCommand) -> int:
        return self._since(_asked_back(undo))

    def changed(self, item: InterventionTransaction) -> int:
        """Since its last change."""

        return self._since(_changed(item))

    def _since(self, event: _Event) -> int:
        """What nobody has remembered yet is happening now."""

        now = self._now()
        return now - self._began.get(event, now)

    def _now(self) -> int:
        return self._clock.continuous_ns() // 1_000_000


def _age(event: _Event, by_the_wall: int) -> int:
    if by_the_wall >= 0:
        return by_the_wall
    # The clock was wrong, then or now, and nobody can tell how long ago it was. In doubt a
    # change can still be undone, and nobody is waited for any longer.
    return 0 if event[0] == _ACCEPTED else -by_the_wall


def _dates(item: InterventionTransaction) -> Iterator[tuple[_Event, int]]:
    """Whatever somebody may ask about it, with its date by the wall clock."""

    yield _changed(item), item.updated_at_unix_ms
    if item.stage is State.APPLIED:
        yield _accepted(item), item.transitions[-1].at_unix_ms
    for undo in item.restore_history:
        yield _asked_back(undo), undo.requested_at_unix_ms


def _accepted(item: InterventionTransaction) -> _Event:
    return _ACCEPTED, item.intervention_id


def _asked_back(undo: InterventionRestoreCommand) -> _Event:
    return _ASKED_BACK, undo.restore_id


def _changed(item: InterventionTransaction) -> _Event:
    return _CHANGED, f"{item.intervention_id} {item.revision}"


__all__ = ["Ages"]
