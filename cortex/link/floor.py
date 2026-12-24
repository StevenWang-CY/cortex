"""Which Mac speaks for Cortex: the holder's side.

The relay grants the floor for a fixed time. Whether a grant is still good is
a question this Mac must be able to answer alone, without asking, at the very
moment it is about to interrupt someone. Two rules make the answer safe:

*   The time is counted from when the request was **sent**. The relay cannot
    have granted it earlier than that, so its own count always ends later.
*   It is counted on a clock that keeps running during sleep. On macOS
    ``time.monotonic()`` stops when the lid closes; a grant measured with it
    would still look fresh the next morning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cortex.link.wire import MAX_TOKEN, Malformed

MARGIN = 0.02
"""Two clocks never run at quite the same rate. This is a hundred times more
than any Mac's crystal drifts, and still less than two seconds of a grant."""

RENEW_AT = 0.5
ASK_AGAIN_MS = 10_000
LONG_AGO_MS = 60_000
"""The relay compares who used their Mac last, to some seconds. When somebody was
at work and when not is none of its business, so it hears no more than this."""


@dataclass(slots=True)
class Floor:
    """What this Mac knows about whose turn it is."""

    mac: str
    holder: str | None = None
    token: int = 0
    _good_until: int = 0
    _asked: dict[int, int] = field(default_factory=dict)
    _number: int = 0
    _last_ask: int | None = None
    _stepped_back: int | None = None
    _lasts: int = 0

    def held(self, steady_ms: int) -> bool:
        """Whether this Mac may speak right now."""

        return self.holder == self.mac and steady_ms < self._good_until

    def ask(self, idle_ms: int, steady_ms: int) -> dict[str, Any]:
        self._number += 1
        self._asked[self._number] = steady_ms
        for old in [n for n in self._asked if n < self._number - 8]:
            del self._asked[old]
        self._last_ask = steady_ms
        idle = min(max(0, idle_ms), LONG_AGO_MS) // 1_000 * 1_000
        return {"op": "floor", "idle_ms": idle, "n": self._number}

    def wants_to_ask(self, active: bool, steady_ms: int) -> bool:
        """Ask while the person is here: to get the floor, and to keep it."""

        if not active:
            return False
        if self.held(steady_ms):
            return self._good_until - steady_ms < self._lasts * RENEW_AT
        return self._last_ask is None or steady_ms - self._last_ask >= ASK_AGAIN_MS

    def may_take_free_floor(self, steady_ms: int) -> bool:
        """Whether to answer "the floor is free" by asking for it at once.

        Everyone may, except a Mac that has just stepped back. Two Macs that
        both snatch at a free floor would otherwise pass it back and forth
        without end; this way each time somebody steps back, one fewer asks.
        """

        return self._stepped_back is None or steady_ms - self._stepped_back >= ASK_AGAIN_MS

    def hear(self, message: dict[str, Any], steady_ms: int) -> None:
        """Take in the relay's word on who holds the floor."""

        token = read_token(message["token"])
        if token < self.token:
            return
        holder, number = message["holder"], message.get("n")
        if holder == self.mac:
            sent = self._asked.pop(number, None) if isinstance(number, int) else None
            if sent is None:
                # Not an answer to anything asked, so nobody knows how old it is.
                return
            self._lasts = int(message["lasts_ms"])
            until = sent + int(self._lasts * (1 - MARGIN))
            self._good_until = max(self._good_until, until) if token == self.token else until
        else:
            self._good_until = 0
        self.token = token
        self.holder = holder

    def ran_out(self, steady_ms: int) -> bool:
        """Whether a grant has ended without being renewed. Says so once."""

        if self.holder != self.mac or self.held(steady_ms):
            return False
        self.holder = None
        return True

    def give_up(self, steady_ms: int, token: int | None = None) -> dict[str, Any] | None:
        """Step back at once, before saying so.

        Requests still on their way are void from here on: their answers were
        written before the relay heard of this, and would hand back a floor
        that already belongs to someone else.

        ``token`` is the grant somebody else is waiting for. This Mac may have
        no idea that it has it: it was given to a process that has died since.
        """

        self._asked.clear()
        if self.holder != self.mac and token is None:
            return None
        self.token = self.token if token is None else token
        self.holder, self._good_until = None, 0
        self._last_ask = self._stepped_back = steady_ms
        return {"op": "yield", "token": self.token}

    def person_is_back(self) -> None:
        """New activity on this Mac: worth asking again without waiting."""

        self._last_ask = self._stepped_back = None

    def lost_touch(self) -> None:
        """The connection is gone. What was granted stays good until it ends."""

        self._asked.clear()
        self._last_ask = None


def read_token(value: Any) -> int:
    """The number of a turn. With one that is too large this Mac would not be let in any more, for it
    tells the relay the latest that it knows."""

    token = int(value)
    if not 0 <= token <= MAX_TOKEN:
        raise Malformed("no such turn")
    return token
