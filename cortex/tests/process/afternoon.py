"""An afternoon at two Macs, in which something is killed in the middle of everything.

In every round somebody does one thing. They work, walk to the other desk, name a goal, pause, go on, or
have Cortex open a page and perhaps close it again. At a moment that chance has chosen one to three of
these are gone without a last word: the Mac they are at, the other one, the relay, the browser, the
network. Then all of it begins again, and has to be as somebody would expect who was there:

*   Both Macs say the same about the goal and about a pause, and it is what was asked for last. What was
    pressed just then may have been heard or not.
*   Every minute of work stands on the day once. If a Mac was killed the last five of what had stood
    there may be missing, and none stands there twice.
*   No page was opened twice, or without a yes. Each that is open has a record and, for as long as that
    was promised, a button that closes it. None is gone that the record says is there.
*   Everything that Cortex has said counts, once and on both.

A seed gives the same choices, and not the same moments, for processes are as fast as the computer
lets them be. So a story that has gone wrong is told step by step, and need not go wrong again.

It leaves out windows and hands, the extensions in a real browser and a real editor, a third Mac, and
what others here try by itself: clocks that are wrong, a network that spoils letters, a full disk.
"""

from __future__ import annotations

import asyncio
import random
import signal
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from websockets.exceptions import ConnectionClosed

from cortex.tests.link.driver import until
from cortex.tests.process.macs import IsGone, Mac, agree
from cortex.tests.process.programs import FarBrowser
from cortex.tests.support.linked import Patient
from cortex.tests.support.programs import Tab

MINUTE = 60_000
LOST = 5 * MINUTE
"""So much of the line of the day may go with a process."""
_CUT_OFF = (IsGone, AssertionError, ConnectionClosed, OSError)
"""How a step ends if whoever it waited for is gone. What it was about is looked at afterwards."""
_SHOWN = {"pause": "Paused", "day": "Done for today", "quiet": "No suggestions", None: ""}
_IS_THERE, _IS_GONE = {"applied", "kept"}, {"restored", "failed", "expired", "abandoned", "rejected"}


class GoneWrong(Exception):
    """Something is not as somebody would expect it."""


@dataclass
class Page:
    """Something that Cortex would like to open."""

    address: str
    mac: Mac
    card: str = ""
    """Its name, once somebody has seen it."""
    pressed: list[str] = field(default_factory=list)
    refused: bool = False
    """Something spoke against it, so nobody has seen it."""


@dataclass
class Work:
    """Somebody was at this Mac. ``measured``: ``None`` if a pause was pressed just then."""

    mac: Mac
    round: int
    began: int
    ended: int
    measured: bool | None


class Afternoon:
    def __init__(self, relay: Patient, macs: Sequence[Mac], seed: int) -> None:
        self.relay, self.macs = relay, list(macs)
        self.at = self.macs[0]
        """Where they sit."""
        self.steps: list[str] = []
        """What has happened, for whoever has to find out why it went wrong."""
        self.rounds = 0
        self.kills: Counter[str] = Counter()
        self._dice = random.Random(seed)
        self._began = time.monotonic()
        self._passed = self._passed_at_the_relay = 0
        """Milliseconds beside the real time."""
        self._goals = {""}
        self._quiet: set[str | None] = {None}
        """What may hold now. As long as nothing is killed that is one thing."""
        self._work: list[Work] = []
        self._stood = dict.fromkeys(self.macs, 0)
        """How many milliseconds stood on the day of each when everybody was back the last time."""
        self._was_killed: set[Mac] = set()
        """In this round."""
        self._pages: list[Page] = []
        self._said_at = 0
        self._browsers = {
            mac: FarBrowser(mac, Tab(1, "A letter", "https://letter.test/")) for mac in self.macs
        }

    async def goes_on(self, seconds: float) -> None:
        for mac, browser in self._browsers.items():
            await mac.says("SETTINGS_SYNC", change={"suggestions_an_hour": 12})
            await browser.comes()
        await self._sit_down()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            await self._round()

    @property
    def _now(self) -> int:
        return time.time_ns() // 1_000_000 + self._passed

    def _note(self, *what: object) -> None:
        self.steps.append(f"{self.rounds:>4}  {' '.join(map(str, what))}")

    # -- what somebody does ----------------------------------------------------------

    async def _works(self) -> None:
        mac, began, minutes = self.at, self._now, self._dice.choice([2, 4, 7, 11])
        self._note("they work at", mac.name, "for", minutes, "minutes")
        paused = {kind in ("pause", "day") for kind in self._quiet}
        measured = None if len(paused) > 1 else paused == {False}
        work = Work(mac, self.rounds, began, began, measured)
        self._work.append(work)
        for _ in range(minutes):
            self._passed += MINUTE
            work.ended = self._now
            await mac.does(works=1)
        work.ended = self._now

    async def _walk_over(self) -> None:
        self.at = next(mac for mac in self.macs if mac is not self.at)
        self._note("they walk over to", self.at.name)
        await self._sit_down()

    async def _sit_down(self) -> None:
        for mac in self.macs:
            await mac.does(idle=0 if mac is self.at else None)

    async def _name_a_goal(self) -> None:
        title = f"Goal {self.rounds}"
        self._note("they name", title)
        self._goals.add(title)
        await self.at.names_a_goal(title)
        await self.at.comes_to(goal=title, within=5)
        self._goals = {title}

    async def _pause(self) -> None:
        kind, minutes = self._dice.choice([("pause", None), ("pause", 90), ("quiet", 60), ("day", None)])
        self._note("they press", kind)
        self._quiet.add(kind)
        await self.at.pauses(minutes, kind)
        await until(lambda: _SHOWN[kind] in self.at.quieted, within=5)
        self._quiet = {kind}

    async def _go_on(self) -> None:
        self._note("they press resume")
        self._quiet.add(None)
        await self.at.resumes()
        await self.at.comes_to(quiet=None, within=5)
        self._quiet = {None}

    async def _see_a_page(self) -> None:
        """Cortex would like to open one. They have it do so, or not, and perhaps take it back."""

        mac, browser = self.at, self._browsers[self.at]
        if self._quiet != {None} or not browser.is_up:
            await self._works()
            return
        # Two cards are ten minutes apart, and hands have to rest before one.
        self._passed += (away := max(0, self._said_at + 11 * MINUTE - self._now) + 5_000)
        await mac.does(passes=away / 1000)
        page = Page(f"https://docs.test/{len(self._pages)}", mac)
        self._pages.append(page)
        await mac.comes_to(may=True, within=6)
        before = mac.card["id"]
        if why := await mac.does(offers=page.address):
            page.refused = True
            self._note("nothing is offered:", why)
            return
        self._said_at = self._now
        await until(lambda: mac.card["phase"] == "proposed" and mac.card["id"] != before, within=5)
        page.card = mac.card["id"]
        self._note("they are offered", page.address)
        if self._dice.random() < 0.15:
            self._quiet.add("quiet")
            await self._press(page, "not_now", "gone")
            await mac.comes_to(quiet="quiet", within=5)
            self._quiet = {"quiet"}
            return
        await self._press(page, "do", "done", "nothing", "unsure")
        if self._dice.random() < 0.5:
            await self._press(page, "undo", "undone", "gone", "unsure")

    async def _press(self, page: Page, act: str, *until_it_is: str) -> None:
        self._note("they press", act)
        page.pressed.append(act)
        await page.mac.answers(act)
        await until(lambda: page.mac.card["phase"] in until_it_is, within=8)
        self._note("the card says", page.mac.card["phase"])

    _STEPS: Sequence[tuple[Callable[[Any], Awaitable[None]], int]] = (
        (_see_a_page, 7), (_works, 4), (_go_on, 4), (_walk_over, 2), (_name_a_goal, 2), (_pause, 1),
    )  # fmt: skip
    """What somebody does, and how often."""

    # -- what happens to it ------------------------------------------------------------

    async def _round(self) -> None:
        self.rounds += 1
        [step] = self._dice.choices([s for s, _ in self._STEPS], [often for _, often in self._STEPS])
        doing = asyncio.ensure_future(step(self))
        longest = self._dice.choice([0.0, 0.03, 0.25, 1.0, 2.0])
        await asyncio.sleep(self._dice.uniform(0, longest))
        gone = await self._something_is_killed()
        await asyncio.wait({doing}, timeout=0.3 if "their Mac" in gone else 25)
        doing.cancel()
        [ended] = await asyncio.gather(doing, return_exceptions=True)
        if isinstance(ended, Exception) and not isinstance(ended, _CUT_OFF):
            raise ended
        await self._all_begins_again(gone)
        await self._is_as_expected()

    async def _something_is_killed(self) -> list[str]:
        here, there = self.at, next(mac for mac in self.macs if mac is not self.at)
        everything = ["their Mac", "the other Mac", "the relay", "the browser", "the network"]
        gone = self._dice.sample(everything, self._dice.choice([1, 1, 1, 2, 3]))
        self._note("killed:", ", ".join(gone))
        self.kills.update(gone)
        self._was_killed = {
            mac for mac, name in ((here, "their Mac"), (there, "the other Mac")) if name in gone
        }
        for mac in self._was_killed:
            mac.is_killed()
        if "the relay" in gone:
            self.relay.end(signal.SIGKILL)
        if "the browser" in gone:
            await self._browsers[here].is_killed()
        if "the network" in gone and here.way is not None:
            here.way.breaks()
        return gone

    async def _all_begins_again(self, gone: Sequence[str]) -> None:
        await asyncio.sleep(self._dice.choice([0.0, 0.0, self._dice.uniform(0, 1)]))
        self.relay.passes((self._passed - self._passed_at_the_relay) / 1000)
        self._passed_at_the_relay = self._passed
        if "the relay" in gone:
            await self.relay.start()
        for mac in (away := [mac for mac in self.macs if not mac.is_up]):
            mac.clock[0] = self._passed
            mac.starts()
        await asyncio.gather(*(mac.is_there() for mac in away))
        for mac in self.macs:
            if mac.clock[0] < self._passed:
                await mac.does(passes=(self._passed - mac.clock[0]) / 1000)
        await self._sit_down()
        for browser in self._browsers.values():
            if not browser.is_up:
                await browser.comes()

    # -- what has to hold ----------------------------------------------------------------

    async def _is_as_expected(self) -> None:
        """Everybody needs a moment to be back. What is not as it should be after that stays so."""

        for mac in self.macs:
            await mac.comes_to(connected=True, within=60)
        await agree(*self.macs)
        end = time.monotonic() + 8
        while wrong := [*await self._words(), *await self._minutes(), *await self._changes()]:
            if time.monotonic() > end:
                raise GoneWrong("\n".join(wrong))
            await asyncio.sleep(0.2)
        there = await self.at.tells()
        self._goals, self._quiet = {there["goal"]}, {there["quiet"]}
        for mac in self.macs:
            self._stood[mac] = _whole(_stays(await mac.does(knows=None)))

    async def _words(self) -> list[str]:
        """The goal, a pause, and how often Cortex has spoken."""

        there = [await mac.tells() for mac in self.macs]
        goals, quiet = {one["goal"] for one in there}, {one["quiet"] for one in there}
        wrong = []
        if len(goals) > 1 or not goals <= self._goals:
            wrong.append(f"the goal is {goals}, and may be {self._goals}")
        if len(quiet) > 1 or not quiet <= self._quiet:
            wrong.append(f"it is {quiet}, and may be {self._quiet}")
        for mac, one in zip(self.macs, there, strict=True):
            if _SHOWN[one["quiet"]] not in mac.quieted or (mac.quieted and one["quiet"] is None):
                wrong.append(f"{mac.name} shows {mac.quieted!r}, and it is {one['quiet']}")
        seen = sum(bool(page.card) for page in self._pages)
        perhaps = sum(not page.card and not page.refused for page in self._pages)
        for mac, one in zip(self.macs, there, strict=True):
            if not seen <= one["marks"] <= seen + perhaps:
                wrong.append(f"{seen} cards were seen, and {mac.name} counts {one['marks']}")
        return wrong

    async def _minutes(self) -> list[str]:
        known = [await mac.does(knows=None) for mac in self.macs]
        wrong = []
        for mac, own in zip(self.macs, known, strict=True):
            stays, may_lack = _stays(own), LOST if mac in self._was_killed else 0
            wrong += [f"{mac.name} counts twice: {pair}" for pair in pairwise(stays) if _cross(*pair)]
            work = [one for one in self._work if one.mac is mac]
            new = sum(
                one.ended - one.began - MINUTE
                for one in work if one.measured and one.round == self.rounds
            )  # fmt: skip
            most = sum(one.ended - one.began for one in work if one.measured is not False)
            # They sit there while the time really passes, too.
            most += round(1000 * (time.monotonic() - self._began)) + 10_000 * (1 + len(work))
            stands, least = _whole(stays), self._stood[mac] + new - may_lack - 5_000
            if not least <= stands <= most:
                wrong.append(
                    f"{mac.name} has {stands / MINUTE:.1f} minutes, and may have from"
                    f" {least / MINUTE:.1f} to {most / MINUTE:.1f}"
                )
            for other, theirs in zip(self.macs, known, strict=True):
                told = sorted((a, b) for a, b in theirs["state"].get("stretches", {}).get(own["mac"], ()))
                wrong += [
                    f"{other.name} counts twice for {mac.name}: {pair}"
                    for pair in pairwise(told) if _cross(*pair)
                ]  # fmt: skip
                wrong += [
                    f"{other.name} knows of {(a, b)} at {mac.name}, which does not"
                    for a, b in told
                    if b - a > 1_000 and not any(c <= a and b <= d + 1 + may_lack for c, d in stays)
                ]
        return wrong

    async def _changes(self) -> list[str]:
        wrong = []
        for mac, browser in self._browsers.items():
            records = await mac.does(records=None)
            for page in (page for page in self._pages if page.mac is mac):
                open_now, record = browser.addresses.count(page.address), records.get(page.card)
                if open_now > 1:
                    wrong.append(f"{page.address} was opened {open_now} times")
                if open_now and "do" not in page.pressed:
                    wrong.append(f"{page.address} is open, and nobody has agreed to that")
                if open_now and (record is None or record in _IS_GONE):
                    wrong.append(f"{page.address} is open, and the record says {record}")
                if not open_now and record in _IS_THERE:
                    wrong.append(f"{page.address} is gone, and the record says {record}")
                if open_now and record == "applied" and not self._can_be_undone(mac, page):
                    wrong.append(f"{page.address} is open, and the card has no way back: {mac.card}")
        return wrong

    def _can_be_undone(self, mac: Mac, page: Page) -> bool:
        """For as long as the card is about it. Somebody may have put it away, or its time is over."""

        card = mac.card
        if card["id"] != page.card or card["phase"] == "gone":
            return page is not self._pages[-1] or self._now - self._said_at > 4 * MINUTE
        return any(choice["act"] == "undo" for choice in [card["main"] or {"act": ""}, *card["asides"]])


def _stays(known: Mapping[str, Any]) -> list[tuple[int, int]]:
    """When somebody was at this Mac, as it knows itself."""

    return sorted((a, b) for day in known["days"].values() for a, b in day["stays"])


def _whole(stays: Iterable[tuple[int, int]]) -> int:
    return sum(b - a for a, b in stays)


def _cross(one: Sequence[int], other: Sequence[int]) -> bool:
    return other[0] < one[1]


def tell(story: Afternoon) -> str:
    """The last rounds, step by step."""

    kills = ", ".join(f"{what} {often}×" for what, often in sorted(story.kills.items()))
    return "\n".join([f"{story.rounds} rounds, killed: {kills}", *story.steps[-60:]])


__all__ = ["Afternoon", "GoneWrong", "tell"]
