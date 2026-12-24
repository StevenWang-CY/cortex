"""In which programs somebody was today that do not say what is in them.

Safari never does, and neither does a browser or an editor that is not connected to Cortex. Of what
they were with there nobody can tell anything but the name of the program. "Focus and strain" says
that name when it has too little else to say. Here it is kept which of them was in front and when,
and the line of the day tells when somebody was there.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable

from cortex.application.clock import Clock
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.presentation.facts import Stay, Stretch
from cortex.services.presentation.line import tidy, total, without

PASSED_BY = 30_000
"""Milliseconds. Whoever had a program in front of them for less was not with anything there."""


class Silent:
    """``stays`` is the line of the day on all their Macs, on which this one is called ``here``.
    ``began`` says when the day began that they are at, and ``could_say`` whether a program is
    connected."""

    def __init__(
        self,
        clock: Clock,
        known: KnownPrograms,
        *,
        here: str,
        stays: Callable[[], Iterable[Stay]],
        began: Callable[[], int],
        could_say: Callable[[str], bool],
    ) -> None:
        self._clock = clock
        self._known = known
        self._here = here
        self._stays = stays
        self._began = began
        self._could_say = could_say
        self._program = ""
        """What is in front, if it says nothing."""
        self._since = 0
        self._before: tuple[Stretch, ...] = ()
        """When which of them was in front before that."""

    def turn(self, program: str) -> None:
        """This is in front from now on, or, if it is empty, something that does speak."""

        if program != self._program:
            began = self._began()
            self._before = tuple(time for time in self._times() if time.end > began)
            self._program, self._since = program, self._clock.unix_ms()

    def forget(self) -> None:
        self._before, self._since = (), self._clock.unix_ms()

    def forget_between(self, first: int, until: int) -> None:
        """Nothing was in front between these two moments."""

        self._before = tuple(time for time in self._before if time.end <= first or until <= time.start)
        if first <= self._since < until:
            self._since = min(until, self._clock.unix_ms())

    def not_connected(self) -> list[str]:
        """Those of today by name that could say what is in them if they were connected."""

        spent, _ = self._spent(self._began())
        return [
            self._known.name_of(program) for program, time in spent.items()
            if time >= PASSED_BY and self._known.can_be_connected(program)
            and not self._could_say(program)
        ]  # fmt: skip

    def most_since(self, moment: int) -> str:
        """The one by name in which they were for more than half of their time since then, or nothing
        if there is none."""

        spent, all_of_it = self._spent(moment)
        [(program, time)] = spent.most_common(1) or [("", 0)]
        return self._known.name_of(program) if 2 * time > all_of_it else ""

    def _spent(self, since: int) -> tuple[Counter[str], int]:
        """How long they were in each since then, and how long they were there at all."""

        stays = without(tidy(self._stays()), [Stretch(0, since)])
        spent: Counter[str] = Counter()
        for time in self._times():
            for stay in stays:
                if stay.mac == self._here:
                    spent[time.what] += max(0, min(time.end, stay.end) - max(time.start, stay.start))
        return spent, total(stays)

    def _times(self) -> tuple[Stretch, ...]:
        if not self._program:
            return self._before
        return *self._before, Stretch(self._since, self._clock.unix_ms(), self._program)


__all__ = ["PASSED_BY", "Silent"]
