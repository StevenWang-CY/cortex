"""Until when nobody is to be spoken to, and until when nothing is measured.

There is one answer to both questions, for everybody who asks. ``quiet`` holds back
suggestions: somebody has just said "Not now", or it is one of the quiet hours of their
week. A ``pause`` stops every sensor as well. ``day`` is a pause until the next morning,
because work is over. Whoever ends their day only after four in the morning wants no pause
for the whole of the next one: theirs is over once they have slept.

A request lasts as long as somebody has asked for, whatever happens to the clock on the wall. The
clock that nobody sets, and that goes on while the Mac sleeps, says when it is over. Whoever sets the
one on the wall is told the hour that it will show then. Once the Mac was started again there is only
that one to go by, and nothing lasts longer than it still had to. The end of a day and the quiet hours
of the week are another matter: these are hours on the wall, and are over when it shows them.

Both the request and its end outlive a restart of Cortex and of the Mac.

Of a person with several Macs a request holds on all of them. They agree on what that is, and
also on when it is over. What this Mac has written down for itself then only counts until it
knows what they have agreed on.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import next_look, wait_until
from cortex.libs.ports.store import Store
from cortex.libs.schemas.views import PauseAct
from cortex.link.shared import Pause
from cortex.services.keeping.record import Record
from cortex.services.keeping.week import Week, quiet_time
from cortex.services.presentation.hours import next_morning
from cortex.services.presentation.words import MINUTE_MS, Calendar

logger = logging.getLogger(__name__)

NOT_NOW = 15
"""Minutes. Whoever turns one suggestion down does not want the next one either."""
TEN_MINUTES = 10
"""So long a break is offered, and so long it is quiet for somebody who takes one. By its length each
of their Macs knows that it is this and no "Not now"."""
SLEPT = 5 * 60 * 60.0
"""Seconds. Whoever has touched nothing for so long after a night of work has slept."""
LOOK = 30.0
"""Seconds. A timer stands still while the Mac sleeps, so nobody waits for one for long."""
_WAS_SET_MS = 30_000
"""By less than that a clock is only put right, and nobody reads the difference."""


class AllMacs(Protocol):
    """The Macs of this person, if there are several."""

    @property
    def belongs(self) -> bool:
        """This Mac is one of them."""

    @property
    def is_open(self) -> bool:
        """It knows what they have agreed on."""

    @property
    def link(self) -> str:
        """Which link it is in. It has another name in each, and none without one."""

    def held(self) -> Pause | None:
        """What holds on all of them. ``by`` is what the person calls the Mac it was made on, if
        that is another."""

    async def pause(self, pause: Pause, left: int | None) -> bool:
        """Have it hold there too, for as many milliseconds as are ``left`` of it, or until somebody
        lifts it. Says whether they will hear of it."""

    async def resume(self) -> bool: ...


class NoOther:
    """There is only this Mac."""

    belongs = is_open = False
    link = ""

    def held(self) -> Pause | None:
        return None

    async def pause(self, pause: Pause, left: int | None) -> bool:
        return False

    async def resume(self) -> bool:
        return False


@dataclass(frozen=True, slots=True)
class _Asked:
    """What somebody asked for, and how much of it is left by the clock nobody sets."""

    pause: Pause
    """By the clock on the wall."""
    ends: int | None
    """The same end on that clock."""


class Quiet:
    """Holds what was asked for, and says so to whoever asks.

    ``changed`` is called whenever the answer is another one, also when something has
    ended by itself, and it is on the disk by then. ``stop`` is called before that, as soon as
    there is a pause: whoever measures something waits for no disk. ``was_over`` says whether the
    day of somebody had ended by the clock at a moment at which they were still up. ``idle`` says
    for how many seconds nobody has touched this Mac, and is asked only after such a night.
    ``older`` is the file in which versions up to 0.6 kept a pause.
    """

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        changed: Callable[[], None],
        *,
        stop: Callable[[], None] = lambda: None,
        was_over: Callable[[int], bool] = lambda moment: False,
        idle: Callable[[], float | None] = lambda: None,
        all_macs: AllMacs | None = None,
        older: Path | None = None,
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._changed = changed
        self._stop = stop
        self._was_over = was_over
        self._idle = idle
        self._touched = 0, 0.0
        """Which such night it is, by when they ended it, and when somebody was at this Mac last since
        then, on the clock nobody sets."""
        self._all = all_macs or NoOther()
        self._older = older
        self._record = Record(store, "quiet", self._to_json)
        self._asked: _Asked | None = None
        self._untold: Literal["", "pause", "resume"] = ""
        """The last press here, if the other Macs have not heard of it."""
        self._of = ""
        """The link in which they have. In another one nobody knows of it."""
        self._telling = asyncio.Lock()
        self._week: Week = {}
        self._said: Pause | None = None
        """What everybody was told last."""
        self._news = asyncio.Event()

    # -- questions ---------------------------------------------------------

    @property
    def now(self) -> Pause | None:
        """What holds at this moment, or nothing."""

        asked = self._in_force()
        if asked is not None and asked.kind != "quiet":
            return asked
        hours = self._hours()
        if asked is None or hours is None:
            return asked or hours
        return asked if asked.until is None or asked.until >= (hours.until or 0) else hours

    @property
    def told(self) -> Pause | None:
        """The same for whoever tells of it. A request, and that it is over, is told once it is on
        the disk."""

        return self._said if self._record.under_way else self.now

    @property
    def on(self) -> bool:
        """Nobody is to be spoken to."""

        return self.now is not None

    @property
    def paused(self) -> bool:
        """Nothing is to be measured either."""

        asked = self._in_force()
        return asked is not None and asked.kind != "quiet"

    @property
    def written(self) -> bool:
        """Whether what is told holds after a restart as well."""

        return self._record.written or not self.by_hand

    @property
    def by_hand(self) -> bool:
        """Somebody has asked for what is told, and "Resume" ends it."""

        return self.told is not None and self.told != self._hours()

    @property
    def is_a_break(self) -> bool:
        """They have taken one, here or at another of their Macs."""

        held = self.told if self.by_hand else None
        if held is None or held.kind != "quiet" or held.until is None:
            return False
        return held.until - held.since == TEN_MINUTES * MINUTE_MS

    # -- requests ----------------------------------------------------------

    async def press(self, act: PauseAct) -> None:
        """Somebody pressed Pause or Resume. The last press counts."""

        if act.kind == "resume":
            await self.resume()
        else:
            await self.hold(act.kind, act.minutes)

    async def hold(self, kind: str, minutes: int | None = None) -> None:
        now = self._clock.unix_ms()
        until = None if minutes is None else now + minutes * MINUTE_MS
        if kind == "day":
            until = next_morning(now, self._calendar())
        await self.take(Pause(kind, now, until))

    async def not_now(self) -> None:
        """Somebody turned a suggestion down. Whatever holds for longer still does."""

        held, until = self.now, self._clock.unix_ms() + NOT_NOW * MINUTE_MS
        if held is None or (held.until is not None and held.until < until and not self.paused):
            await self.hold("quiet", NOT_NOW)

    async def take(self, pause: Pause) -> None:
        """From now on this holds, instead of what held before."""

        self._asked, self._untold = self._begin(pause), "pause"
        await self._keep()
        await self._tell_the_others()

    async def resume(self) -> None:
        """Whatever was asked for is over. The quiet hours of the week are not."""

        # A Mac by itself has nothing to take back elsewhere, also if it is linked later.
        self._asked, self._untold = None, "resume" if self._all.belongs else ""
        await self._keep()
        await self._tell_the_others()

    async def _keep(self) -> None:
        """Nobody hears of a pause that a crash could still undo. But it holds from now on."""

        if self.paused:
            self._stop()
        await self._record.write()
        self._tell()

    async def _tell_the_others(self) -> None:
        """What was pressed here holds at once, and there as soon as they can be told."""

        async with self._telling:
            asked, link = self._asked, self._all.link
            if self._is_known_there or not self._all.is_open:
                return
            if self._untold == "resume":
                told = await self._all.resume()
            elif asked is None or self._in_force() is None:
                told = True
            else:
                left = None if asked.ends is None else asked.ends - self._steady()
                told = await self._all.pause(asked.pause, left)
            if told and self._asked is asked:
                self._untold, self._of = "", link
                await self._record.write()

    @property
    def _is_known_there(self) -> bool:
        """Whoever this Mac is linked to now has heard what was pressed here last."""

        return not self._untold and self._of == self._all.link

    def set_week(self, week: Week) -> None:
        self._week = week
        self._tell()

    # -- time --------------------------------------------------------------

    async def load(self) -> None:
        """Go on with what was asked for before Cortex was started again."""

        kept, written = await self._record.read(), True
        if kept:
            self._asked = self._from_json(kept)
            self._untold, self._of = kept.get("untold", ""), kept.get("of", "")
        elif self._older is not None and _was_paused(self._older):
            self._asked = self._begin(Pause("pause", self._clock.unix_ms()))
            written = await self._record.write()
        if self._older is not None and written:
            # Nobody reads it any more. If somebody has locked it, it stays.
            with suppress(OSError):
                self._older.unlink()
        self._tell()

    async def look(self) -> None:
        """Notice what has ended, or begun, by itself or on another Mac."""

        if self._have_slept():
            await self.resume()
        await self._tell_the_others()
        before, now = self._asked, self._in_force()
        if now is None:
            self._asked = None
        elif before is None or now != before.pause:
            self._asked = self._begin(now)
        elif not self._goes_by_the_others:
            self._asked = self._by_the_wall(before)
        if self._asked != before:
            await self._keep()
        else:
            self._tell()

    async def run(self) -> NoReturn:
        clock = asyncio.get_running_loop().time
        while True:
            await self.look()
            self._news.clear()
            held = self.now
            if held.until is None if held else not self._week:
                # Nothing begins or ends by itself.
                await self._news.wait()
                continue
            at = next_look(LOOK, clock())
            for left in self._over_in():
                at = min(at, clock() + left / 1000 + 0.01)
            await wait_until(at, self._news)

    def _over_in(self) -> list[int]:
        """In how many milliseconds something that holds now may be over, by either clock."""

        held, asked = self.now, self._asked
        by_the_wall = held.until - self._clock.unix_ms() if held and held.until else 0
        by_itself = asked.ends - self._steady() if asked and asked.ends else 0
        return [left for left in (by_the_wall, by_itself) if left > 0]

    def _have_slept(self) -> bool:
        """They are back after the night that they ended too late for the clock."""

        held = self._in_force()
        if held is None or held.kind != "day" or not self._was_over(held.since):
            return False
        if (idle := self._idle()) is None:
            return False
        now, (night, before) = self._steady() / 1000, self._touched
        if night != held.since:
            # The press was the last that is known.
            before = now - (self._clock.unix_ms() - held.since) / 1000
        last = max(before, now - idle)
        self._touched = held.since, last
        return last - before >= SLEPT

    def _hours(self) -> Pause | None:
        if not self._week:
            return None
        return quiet_time(self._week, self._clock.unix_ms(), self._calendar())

    def _in_force(self) -> Pause | None:
        if self._goes_by_the_others:
            return self._all.held()
        if self._asked is None:
            return None
        pause, ends = self._asked.pause, self._asked.ends
        if pause.kind == "day":
            return pause if pause.covers(self._clock.unix_ms()) else None
        return pause if ends is None or self._steady() < ends else None

    @property
    def _goes_by_the_others(self) -> bool:
        return self._all.is_open and self._is_known_there

    def _begin(self, pause: Pause) -> _Asked:
        if pause.until is None:
            return _Asked(pause, None)
        return _Asked(pause, self._steady() + pause.until - self._clock.unix_ms())

    def _by_the_wall(self, asked: _Asked) -> _Asked:
        """The same request, by what the clock on the wall shows now. Somebody may have set it."""

        pause, ends, now = asked.pause, asked.ends, self._clock.unix_ms()
        if pause.until is None or ends is None:
            return asked
        set_by = now - self._steady() - (pause.until - ends)
        if abs(set_by) >= _WAS_SET_MS:
            pause = pause.beginning(pause.since + set_by)
        if pause.kind == "day":
            pause = replace(pause, until=next_morning(now, self._calendar()))
        return asked if pause == asked.pause else self._begin(pause)

    def _steady(self) -> int:
        return self._clock.continuous_ns() // 1_000_000

    def _tell(self) -> None:
        told = self.told
        self._news.set()
        if told != self._said:
            self._said = told
            self._changed()

    # -- on the disk -------------------------------------------------------

    def _to_json(self) -> dict[str, Any]:
        if self._asked is None:
            return {"kind": None, "untold": self._untold, "of": self._of}
        pause, ends = self._asked.pause, self._asked.ends
        left = None if ends is None else ends - self._steady()
        return {
            "kind": pause.kind, "since": pause.since, "until": pause.until, "by": pause.by,
            "boot": self._clock.machine_boot, "ends": ends, "left": left, "untold": self._untold,
            "of": self._of,
        }  # fmt: skip

    def _from_json(self, kept: Mapping[str, Any]) -> _Asked | None:
        """The clock that nobody sets begins anew when the Mac is started. So only the one on the
        wall can tell how long that was off. If it was set back meanwhile, nothing lasts longer than
        it still had to."""

        if kept["kind"] is None:
            return None
        pause = Pause(kept["kind"], kept["since"], kept["until"], kept["by"])
        boot = self._clock.machine_boot
        if pause.until is None or (boot and kept["boot"] == boot):
            return _Asked(pause, kept["ends"])
        left = min(kept["left"], pause.until - self._clock.unix_ms())
        again = Pause(pause.kind, pause.since, self._clock.unix_ms() + left, pause.by)
        return self._begin(again)


def _was_paused(path: Path) -> bool:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as error:
        logger.warning("Whether Cortex was paused cannot be read: %s", error)
        return False
    return isinstance(kept, dict) and kept.get("quiet_mode_indefinite") is True


__all__ = ["LOOK", "NOT_NOW", "AllMacs", "NoOther", "Quiet"]
