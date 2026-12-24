"""How long somebody was in programs today that do not say what is in them.

Safari never does, and neither does a browser or an editor that is not connected to Cortex. Of what
they were with there nobody can tell anything but the name of the program. "Focus and strain" says
that name when it has too little else to say.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from cortex.application.clock import Clock
from cortex.services.context_engine.known import name_of, who_answers
from cortex.services.estimate.fronts import ABSENCE
from cortex.services.presentation.facts import Stretch

PASSED_BY = 30_000
"""Milliseconds. Whoever had a program in front of them for less was not with anything there."""


class Silent:
    """``began`` says when the day began that they are at, and ``could_say`` whether a program is
    connected."""

    def __init__(
        self, clock: Clock, *, began: Callable[[], int], could_say: Callable[[str], bool]
    ) -> None:
        self._clock = clock
        self._began = began
        self._could_say = could_say
        self._program = ""
        """What is in front, if it says nothing."""
        self._last = 0
        """When they were there last, in Unix milliseconds."""
        self._times: list[Stretch] = []
        """When which of these programs was in front of somebody who was there."""

    def turn(self, program: str) -> None:
        """This is in front of them from now on, or, if it is empty, something that does speak."""

        if program != self._program:
            self.here(0.0)
            self._program = program

    def here(self, ago: float) -> None:
        """They were there so many seconds ago, and since the time before as well, if that was no
        absence."""

        since, self._last = self._last, max(self._last, self._clock.unix_ms() - round(ago * 1000))
        if not self._program or not since < self._last < since + 1000 * ABSENCE:
            return
        begun = self._times[-1] if self._times else None
        if begun is not None and (begun.end, begun.what) == (since, self._program):
            self._times[-1] = replace(begun, end=self._last)
            return
        began = self._began()
        self._times = [time for time in self._times if time.end > began]
        self._times.append(Stretch(since, self._last, self._program))

    def forget(self) -> None:
        self._times = []

    def not_connected(self) -> list[str]:
        """Those of today by name that could say what is in them if they were connected."""

        return [
            name_of(program) for program, spent in self._spent(self._began()).items()
            if spent >= PASSED_BY and who_answers(program) and not self._could_say(program)
        ]  # fmt: skip

    def most_of(self, worked: int, since: int) -> str:
        """Somebody has worked for so many milliseconds since then. The one by name in which more
        than half of that was, or nothing if there is none."""

        program, spent = max(self._spent(since).items(), key=lambda item: item[1], default=("", 0))
        return name_of(program) if 2 * spent > worked else ""

    def _spent(self, since: int) -> Counter[str]:
        spent: Counter[str] = Counter()
        for time in self._times:
            spent[time.what] += max(0, time.end - max(time.start, since))
        return spent


__all__ = ["PASSED_BY", "Silent"]
