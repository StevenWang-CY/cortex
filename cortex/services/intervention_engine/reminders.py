"""What each client was told since it connected, and when it has to hear it again.

When to repeat something is decided by ``to_say`` in ``countermand.coordinator``.
Nothing in here is written down: a daemon that begins anew says everything anew. And it is
nothing but names that were made up by chance. They go when nobody waits for them any more.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable

from countermand.coordinator import FIRST_PAUSE_MS, Told, to_say

from cortex.application.clock import Clock


class Reminders:
    """Counts how often something was said, on a clock that counts sleep."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._told: dict[str, dict[str, Told]] = {}

    def due(
        self,
        client_id: str,
        *,
        undos: Collection[str],
        news: Collection[str],
        just_connected: bool = False,
    ) -> frozenset[str]:
        """Which of this has to be said to it now. It counts as said when this returns, and
        what is not in here any more is forgotten."""

        before = {} if just_connected else self._told.get(client_id, {})
        told = {what: when for what, when in before.items() if what in undos or what in news}
        self._told[client_id] = told
        due = to_say(undos, news, told=told, now=self._now())
        for what in due:
            self.said([client_id], what)
        return due

    def said(self, clients: Iterable[str], what: str) -> None:
        """Count it. Twice within the shortest pause is once: whoever sends what is due
        says so too."""

        now = self._now()
        for client_id in set(clients):
            told = self._told.setdefault(client_id, {})
            before = told.get(what)
            if before is None or now - before.at >= FIRST_PAUSE_MS:
                told[what] = (before or Told(0, 0)).again(now)

    def _now(self) -> int:
        return self._clock.continuous_ns() // 1_000_000


__all__ = ["Reminders"]
