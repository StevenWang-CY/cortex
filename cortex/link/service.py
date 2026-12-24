"""The link of this Mac, as the rest of Cortex sees it.

It is there whether or not this Mac is linked to another, because it also keeps account of the
two limits: how often Cortex may speak in an hour, and what it may spend in a day. For a Mac by
itself that is all it does. It then opens nothing: no Keychain, no socket and no timer, and what
is large is not even loaded.

What there is to know about a link that this Mac takes part in is with its :class:`Driver`, for as
long as there is one. Here is how a link begins and how it ends, in an order that can be cut off
anywhere:

*   **Beginning.** The keys come first, then the mark beside the database, then everything else
    in one transaction. Keys without a link mean nothing, and the next start removes them. A link
    without keys could never be opened.
*   **Leaving.** That the person wants it is written down first. So it happens in any case, also
    if this process ends before the others were told. The records go next, the keys last.

What other Macs had told this one stays here when the link is over. Their part of the days would
otherwise be gone.

What the Macs tell each other, and what becomes of that here, is the business of whoever builds
this: ``hear`` is told everything, one after the other, and ``changed`` is called when somebody
could see that the link stands otherwise now.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, NoReturn

from cortex.application.clock import Clock
from cortex.libs.ports.spending import NotKept, Spent, Verdict
from cortex.libs.utils import hardware
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link import shared_json
from cortex.link.connection import Patience
from cortex.link.driver import Barred, Driver, Opened, Shut, Surroundings, Told
from cortex.link.outcome import Belonging, Instant, LeftOff, Outcome, Trouble
from cortex.link.purse import Purse, two_purses
from cortex.link.shared import (
    DAY_MS,
    HOUR_MS,
    INTERRUPTIONS,
    MONEY,
    MacInfo,
    Pause,
    Quiet,
    Shared,
    Written,
)
from cortex.link.stamps import Stamp
from cortex.link.vault import Keychain, Keys, Mark, Secrets, Vault
from cortex.storage.database import SQLiteDatabase, StorageError
from cortex.storage.link_store import LinkStore

if TYPE_CHECKING:
    from cortex.link.meeting import Admission, Arrival
    from cortex.link.node import Node

logger = logging.getLogger(__name__)

MOST_FOR_ONE_REQUEST: Final = 550_000
"""Millionths of a dollar. The Mac in use keeps so much in hand, and no request costs more."""
GOODBYE_WITHIN: Final = 5.0
LETTING_IN_WITHIN: Final = 12.0
CLOSES_WITHIN: Final = 1.0
"""Seconds. Whoever has pressed something waits for twenty, so the reason has to come before."""
MARK: Final = "linked-here"
"""The name of an empty file beside the database."""

_LINK, _PAST, _NAME, _WORD = "service/link", "service/past", "service/name", "service/word"
_KEYS_OF_NOTHING: Final = "service/keys of nothing"
"""What is written down beside the records of the node, which has names of its own for those. The
last one says that there may be keys in the Keychain that belong to no link."""
_NAMELESS: Final = "Another Mac"
_NO_LIMIT: Final = 1 << 53
_WORD_LASTS_MS: Final = 7 * DAY_MS
"""That a link has ended is worth a word for so long."""
_IN_THE_WAY: Final = ("relay differs", "clocks disagree", "kept back", "needs update", "broken entry")
"""Troubles of a link that is connected, the worst first."""


class NotLetIn(Exception):
    """The other Mac does not belong now, and nothing has changed. ``why`` is a word of the relay,
    or of the way there, or nothing."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True, slots=True)
class Ended:
    """This Mac belongs to no link any more."""


@dataclass(frozen=True, slots=True)
class About:
    """Which link this Mac belongs to, and as whom."""

    space: str
    mac: str
    relay: str
    leaving: bool = False
    """The person wants out."""
    brought: bool = False
    """The others have been told what was known here before."""
    names: Mapping[str, str] = field(default_factory=dict)
    """What the person calls each of them, for as long as nobody can open what they have said."""

    def to_json(self) -> dict[str, Any]:
        return {
            "space": self.space, "mac": self.mac, "relay": self.relay, "leaving": self.leaving,
            "brought": self.brought, "names": dict(self.names),
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class Known:
    """One of the Macs, as this one sees it."""

    id: str
    name: str
    here: bool = False
    speaks: bool = False
    connected: bool = False
    seen: int | None = None
    """When it was connected last, by the clock of the relay. Unix milliseconds."""
    unlinking: bool = False


@dataclass(frozen=True, slots=True)
class Status:
    """How the link stands."""

    macs: tuple[Known, ...]
    """This one first. A Mac by itself is alone in here."""
    relay: str = ""
    connected: bool = False
    connecting: bool = False
    unsent: int = 0
    trouble: tuple[str, str, str] | None = None
    """What is wrong, the name of the Mac it is about if that is another one, and a detail."""
    since: int | None = None
    """Since when nobody can be reached. Unix milliseconds."""


class LinkService:
    """``idle`` says for how many seconds nobody has touched this Mac, or ``None`` if nobody can
    be there. It is not asked while ``paused`` says so. The last five are for tests: a store that
    is no Keychain, the number and the name of another computer, somebody who waits less, and a
    file that needs no word with Time Machine."""

    def __init__(
        self,
        database: SQLiteDatabase,
        clock: Clock,
        *,
        hear: Callable[[Told | Ended], Awaitable[None]],
        changed: Callable[[], None],
        idle: Callable[[], float | None],
        paused: Callable[[], bool],
        enabled: bool = True,
        app: str = "",
        secrets: Secrets | None = None,
        number: Callable[[], str] = hardware.number,
        computer: Callable[[], hardware.Computer] = hardware.computer,
        patience: Callable[[], Patience] = Patience,
        stays_here: Callable[[Path], None] | None = None,
    ) -> None:
        self._clock = clock
        self._hear, self._changed = hear, changed
        self._idle, self._paused = idle, paused
        self.enabled = enabled
        """This Mac may be linked at all. If not, there is no link, whatever stands on the disk."""
        self._app = app
        self._computer = computer
        self._vault = Vault(secrets or Keychain(), number=number)
        self._patience = patience
        self._store = LinkStore(database)
        self._mark = Mark(database.path.with_name(MARK), stays_here)
        self._account = _Account(clock)
        self._manner = True, False

        self._about: About | None = None
        self._driver: Driver | None = None
        self._keys: Keys | None = None
        self._door: str | None = None
        self._past = Shared()
        """What other Macs had told this one in a link that it has left."""
        self._name: MacInfo | None = None
        self._word = ""
        """What became of the last link, until somebody has read it."""
        self._letting_in = 0
        self._has_keys_of_nothing = False
        self._turn = asyncio.Lock()
        self._coming_or_going = asyncio.Lock()
        """What one link leaves behind in the Keychain goes before another one puts something there."""
        self._begun = asyncio.Event()
        self._news: asyncio.Queue[Told | Ended] = asyncio.Queue()
        self._both: tuple[Shared, Shared, Shared] | None = None

    # -- the beginning -------------------------------------------------------

    async def load(self) -> bool:
        """Take up what was written down. Nothing else is opened yet. Says whether anything was
        used of the limits before."""

        kept, damaged = await self._store.load()
        self._account.remember(kept.get("purses"), sound="purses" not in damaged)
        self._past = _read(kept.get(_PAST))
        self._name = MacInfo(*kept[_NAME]) if kept.get(_NAME) else None
        self._word, at = kept.get(_WORD) or ("", 0)
        if self._clock.unix_ms() - at > _WORD_LASTS_MS:
            self._word = ""
        if _LINK in damaged:
            self._word = "lost"
        self._has_keys_of_nothing = bool(kept.get(_KEYS_OF_NOTHING))
        if (link := kept.get(_LINK)) is None:
            self._mark.remove()
        elif self.enabled:
            self._drive(About(**link), _read((kept.get("snapshot") or {}).get("state")))
        if not self.enabled:
            self._word = "switched off"
        return "purses" in kept or "purses" in damaged

    def _drive(self, about: About, state: Shared) -> None:
        self._about = about
        self._driver = Driver(
            about.relay, about.space, self._store, self._clock,
            Surroundings(
                idle=self._idle, paused=self._paused, door=lambda: self._door, build=self._build,
                speaks=lambda: self._manner,
            ),
            state=state, turn=self._turn, tell=self._news.put_nowait, told=self._news.join,
            changed=self._changed, patience=self._patience,
        )  # fmt: skip
        self._begun.set()

    async def run(self) -> NoReturn:
        """Everything that goes on by itself. Without a link all of it waits for one."""

        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._tell_all())
            if self._has_keys_of_nothing:
                tasks.create_task(self._tidy_the_keychain())
            while True:
                await self._begun.wait()
                self._begun.clear()
                if (driver := self._driver) is not None:
                    if not self.belongs:
                        tasks.create_task(self._leave_at_last())
                    await driver.run()

    async def _leave_at_last(self) -> None:
        """The person wanted it, and Cortex ended before it was done."""

        try:
            await self.leave()
        except Exception as error:
            logger.warning("The link is left with the next start: %s", type(error).__name__)

    async def _tell_all(self) -> NoReturn:
        while True:
            news = await self._news.get()
            try:
                await self._note_their_names()
                await self._hear(news)
                if isinstance(news, Trouble) and news.what == "unlinked" and self._driver:
                    await self._forget(self._driver, "unlinked")
                elif isinstance(news, Belonging | Opened):
                    await self._if_alone()
            except Exception:
                logger.exception("Something from another Mac could not be carried out")
            finally:
                self._news.task_done()

    async def _note_their_names(self) -> None:
        async with self._turn:
            if self._about is not None and self._node is not None:
                names = {mac: self.called(mac) for mac in self._node.macs}
                if names != self._about.names:
                    self._about = replace(self._about, names=names)
                    await self._store.keep({_LINK: self._about.to_json()})

    # -- how it stands -------------------------------------------------------

    @property
    def belongs(self) -> bool:
        """This Mac belongs to a link, whether or not it can take part in it now."""

        return self._about is not None and not self._about.leaving

    @property
    def is_open(self) -> bool:
        """It takes part: whatever happens here is written into its log, now or later."""

        return self.belongs and self._node is not None

    @property
    def mac(self) -> str:
        """What this Mac is called in the logs, or nothing."""

        return "" if self._about is None else self._about.mac

    @property
    def relay(self) -> str:
        return "" if self._about is None else self._about.relay

    @property
    def door(self) -> str:
        """The key of the relay, for the next Mac that is let in."""

        return self._door or ""

    @property
    def brought(self) -> bool:
        return self._about is not None and self._about.brought

    @property
    def is_first(self) -> bool:
        """This Mac has founded the link, so there is nothing it would have to read first."""

        return self._node is not None and self._node.roster[0]["by"] == self.mac

    @property
    def state(self) -> Shared:
        """What the Macs agree on, as far as this one knows."""

        return Shared() if self._driver is None else self._driver.state

    @property
    def past(self) -> Shared:
        """What other Macs had told this one in a link that it has left."""

        return self._past

    def known(self) -> Shared:
        """All of it together."""

        state = self.state
        if not self._past:
            return state
        if self._both is None or self._both[0] is not state or self._both[1] is not self._past:
            self._both = state, self._past, state.merge(self._past)
        return self._both[2]

    def others(self) -> frozenset[str]:
        """The Macs that belong beside this one."""

        return frozenset() if self._node is None else frozenset(self._node.macs - {self.mac})

    def held(self) -> Quiet | None:
        """The pause that holds on all Macs, by both clocks."""

        return None if self._node is None else self._node.quiet(self._now())

    def called(self, mac: str) -> str:
        """What the person calls it, or nothing."""

        if mac == self.mac:
            return self.name.name
        info = self.known().macs.get(mac)
        return "" if info is None else info.value.name

    @property
    def name(self) -> MacInfo:
        """This Mac, for the others."""

        shared = self.state.macs.get(self.mac)
        return shared.value if shared is not None else self._name or MacInfo("This Mac")

    def status(self) -> Status:
        node, driver, trouble = self._node, self._driver, self._trouble()
        me = Known(self.mac or "here", self.name.name, here=True)
        if driver is None or not self.belongs:
            return Status((me,), trouble=trouble)
        if node is None:
            names = {} if self._about is None else self._about.names
            others = [Known(mac, n or _NAMELESS) for mac, n in names.items() if mac != self.mac]
            return Status((me, *_in_order(others)), self.relay, trouble=trouble)
        up, holder = driver.is_up, node.floor.holder
        others = [
            Known(
                mac, self.called(mac) or _NAMELESS, speaks=up and holder == mac,
                connected=mac in node.here, seen=node.seen.get(mac), unlinking=mac in node.unlinking,
            )
            for mac in node.macs - {self.mac}
        ]  # fmt: skip
        me = replace(me, speaks=self.speaks, connected=up)
        return Status(
            (me, *_in_order(others)), self.relay, connected=up,
            connecting=not up and driver.connecting, unsent=node.unsent, trouble=trouble,
            since=None if up else driver.apart_since,
        )  # fmt: skip

    def _trouble(self) -> tuple[str, str, str] | None:
        """The one that is in the way of the others."""

        if (driver := self._driver) is None:
            return (self._word, "", "") if self._word else None
        if driver.barred:
            return driver.barred, "", ""
        if driver.unreached not in ("", "no answer"):
            return driver.unreached, "", ""
        for what in _IN_THE_WAY:
            if (trouble := driver.troubles.get(what)) is not None:
                about = "" if trouble.mac == self.mac else self.called(trouble.mac)
                return what, about, trouble.detail
        return None

    @property
    def _node(self) -> Node | None:
        return None if self._driver is None else self._driver.node

    def _now(self) -> Instant:
        return Instant(self._clock.unix_ms(), self._clock.continuous_ns() // 1_000_000)

    # -- the two limits ------------------------------------------------------

    def set_limits(self, *, an_hour: int | None, micros: int | None) -> None:
        """What the person has chosen here. ``None`` is no limit. In a link the last word of any
        Mac goes before it."""

        self._account.limits = {INTERRUPTIONS: an_hour, MONEY: micros}

    def set_manner(self, *, speaks: bool, speaks_apart: bool) -> None:
        """Whether Cortex may suggest anything on this Mac at all, and whether it may do so while
        the others cannot be reached."""

        self._manner = speaks, speaks_apart
        self.look_now()

    def may_speak(self) -> Verdict:
        if self._node is not None:
            found = self._node.may_speak(self._now())
            return Verdict(found.may, found.why)
        if self._waits_for_the_others:
            return Verdict(False, "out of touch")
        return self._account.may_speak()

    async def speak(self, kind: str) -> Verdict:
        """Why Cortex speaks stays here: the others hear only when it was."""

        try:
            if self._driver is not None and self._node is not None:
                found = await self._driver.act(lambda node, now: node.speak("suggestion", now))
                return Verdict(found.may, found.why)
            if self._waits_for_the_others:
                return Verdict(False, "out of touch")
            may = await self._take(INTERRUPTIONS, 1)
        except (Shut, StorageError):
            return Verdict(False, "not kept")
        return Verdict(may, "" if may else "enough")

    def fits(self, micros: int) -> Verdict:
        if self._node is not None:
            left = self._node.left(MONEY, self._now())
        else:
            left = self._account.left(MONEY, its_share=self._waits_for_the_others)
        if max(1, micros) <= left:
            return Verdict(True)
        spent, alone = self.spent(), self._driver is None or self._driver.is_up
        is_full = spent.limit is not None and spent.micros + micros > spent.limit
        return Verdict(False, "enough" if alone or is_full else "out of touch")

    async def reserve(self, micros: int) -> bool:
        try:
            if self._driver is not None and self._node is not None:
                return await self._driver.act(lambda node, now: node.reserve(micros, now))
            return await self._take(MONEY, max(1, micros), its_share=self._waits_for_the_others)
        except (Shut, StorageError) as error:
            raise NotKept from error

    async def settle(self, reserved: int, micros: int) -> None:
        try:
            if self._driver is not None and self._node is not None:
                await self._driver.do(lambda node, now: node.settle(reserved, micros, now))
                return
            self._account.correct(max(1, reserved), micros)
            await self._write_account()
        except (Shut, StorageError) as error:
            # What was set aside stays set aside, and that is the most it can have been.
            logger.warning("What something has cost was not written down: %s", type(error).__name__)

    async def take_over(self, micros: int) -> None:
        """An earlier version of Cortex has spent so much today."""

        self._account.correct(0, micros)
        try:
            await self._write_account()
        except StorageError as error:
            logger.warning("What was spent before is not written down: %s", type(error).__name__)

    def spent(self) -> Spent:
        """On all Macs together, as far as this one has heard."""

        if self._node is None:
            return Spent(self._account.recent(MONEY), self._account.limits[MONEY])
        since = self._clock.unix_ms() - DAY_MS
        return Spent(self.state.spent_since(since), self._node.limit(MONEY))

    def spent_here(self) -> dict[tuple[str, int], int]:
        """The money that this Mac has spent in the last 24 hours, by the hour, as the others would
        have heard of it."""

        if self._node is None:
            return {}
        now, found = self._now(), dict[tuple[str, int], int]()
        for micros, at in self._node.purses[MONEY].used:
            hour = (now.wall_ms - now.steady_ms + at) // HOUR_MS
            found[self.mac, hour] = found.get((self.mac, hour), 0) + micros
        return {hour: micros for hour, micros in found.items() if micros}

    @property
    def _waits_for_the_others(self) -> bool:
        """There are others whose word counts, although nobody here knows it now. That is not so
        for a copy of another Mac, or for one that has lost its keys: nobody will ever hear of
        these two."""

        return self._driver is not None and self._driver.barred not in ("copied", "lost")

    async def _take(self, name: str, units: int, *, its_share: bool = False) -> bool:
        """While there is no node. What cannot be written down is not used either."""

        if not self._account.take(name, units, its_share=its_share):
            return False
        try:
            await self._write_account()
        except StorageError:
            self._account.give_back(name, units)
            raise
        return True

    async def _write_account(self) -> None:
        async with self._turn:
            await self._store.keep({"purses": self._account.to_json()})

    # -- what the person or Cortex does ----------------------------------------
    #
    # Each of these raises Shut or StorageError if it could not be written down.

    async def pause(self, name: str, pause: Pause) -> None:
        await self._open_one.do(lambda node, now: node.pause(name, pause, now))

    async def resume(self) -> None:
        await self._open_one.do(lambda node, now: node.resume(now))

    async def share(self, change: Callable[[Shared, Callable[[], Stamp]], Shared]) -> Shared:
        """Tell the others. ``change`` is given what all agree on at this moment, and a way to date
        what it writes. Returns what it was."""

        def work(node: Node, now: Instant) -> tuple[Shared, Outcome]:
            made = change(node.state, lambda: node.stamp(now))
            return made, node.share(made, now)

        return await self._open_one.act(work)

    async def limit(self, limits: Mapping[str, int | None]) -> Stamp:
        """For every Mac, from now on. Returns the date of it."""

        def work(node: Node, now: Instant) -> tuple[Stamp, Outcome]:
            out = node.set_limits(limits, now)
            return max(node.state.limits[name].at for name in limits), out

        return await self._open_one.act(work)

    async def left_off(self, workspace: Mapping[str, Any] | None) -> None:
        """Offer what is open here to the others, or take the offer back."""

        await self._open_one.do(lambda node, now: node.left_off(workspace, now))

    def offered(self) -> LeftOff | None:
        """Where the person left off on another Mac, while that is still today's news."""

        return None if self._node is None else self._node.offered(self._now())

    @property
    def speaks(self) -> bool:
        """The person is at this Mac, as far as all of them know."""

        return self._node is not None and self._node.floor.held(self._now().steady_ms)

    def label(self, name: str) -> str:
        """What something is called between the Macs of this link. To anybody else it says nothing."""

        return "" if self._node is None else self._node.keyring.label(name)

    async def forget_everything(self) -> int:
        """On all Macs, whatever was before this moment. Returns that moment, in Unix ms."""

        def work(node: Node, now: Instant) -> tuple[int, Outcome]:
            out = node.forget_everything(now)
            return node.state.cleared[node.mac], out

        until = await self._open_one.act(work)
        await self.forget_the_past()
        return until

    async def forget_the_past(self) -> None:
        """What was left from a link before this one."""

        async with self._turn:
            await self._store.keep({_PAST: None}, firm=True)
            self._past = Shared()

    async def tidy(self) -> None:
        """Let go of what is left from a link before this one as soon as nobody in a link would have
        it any more. Comes once a day, when it is sure which day that is. In a link the node sees
        to it."""

        async with self._turn:
            past = self._past.prune(self._clock.unix_ms())
            if not (past.stretches or past.sessions or past.marks):
                past = Shared()  # Only the names of Macs are left.
            if past != self._past:
                await self._store.keep({_PAST: shared_json.to_json(past) or None})
                self._past = past

    async def has_brought(self) -> None:
        """What was known here before is with the others now, and need not stand here twice."""

        async with self._turn:
            if self._about is not None:
                about = replace(self._about, brought=True)
                await self._store.keep({_LINK: about.to_json(), _PAST: None})
                self._about, self._past = about, Shared()

    async def rename(self, name: str) -> None:
        """This Mac, for all of them."""

        info = replace(self.name, name=name, app=self._app)
        async with self._turn:
            await self._store.keep({_NAME: [info.name, info.model, info.app]})
            self._name = info
        if self.is_open:
            await self.share(lambda _, stamp: Shared(macs={self.mac: Written(info, stamp())}))
        self._changed()

    async def find_out_its_name(self) -> MacInfo:
        """What macOS calls this computer, unless the person has a name for it already."""

        if not self.has_a_name:
            found = await asyncio.to_thread(self._computer)
            model = ", ".join(part for part in (found.name, found.chip) if part)
            called = found.name if self._name is None else self._name.name
            info = MacInfo(called, model, self._app)
            async with self._turn:
                await self._store.keep({_NAME: [info.name, info.model, info.app]})
                self._name = info
            self._changed()
        return self.name

    @property
    def has_a_name(self) -> bool:
        """Somebody has found out what this Mac is called, and what kind it is."""

        return self._name is not None and bool(self._name.model)

    @property
    def _open_one(self) -> Driver:
        if self._driver is None:
            raise Shut
        return self._driver

    # -- coming and going ----------------------------------------------------

    async def join(self, admission: Admission, keys: Keys) -> None:
        """Take part in the link that this Mac was let into, in place of the one it was in.

        Raises ``KeychainSilent`` or ``StorageError``.
        """

        about = About(admission.space, keys.identity.mac, admission.relay)
        await self._begin(about, keys, admission.door, admission.roster)

    async def _found(self, relay: str, door: str) -> None:
        """Begin a link that has this Mac alone in it, in place of the one it was in."""

        from cortex.link.envelope import Identity, Keyring, new_id
        from cortex.link.roster import found

        identity = Identity.create()
        about = About(new_id(), identity.mac, relay)
        await self._begin(about, Keys(identity, Keyring.create()), door, [found(identity)])
        self._open_one.is_unheard_of = True

    async def _begin(self, about: About, keys: Keys, door: str, roster: list[Any]) -> None:
        await self.find_out_its_name()
        await self._vault.door()  # Before anything ends: does the Keychain answer at all?
        if self._about is not None:
            await self.leave()
        async with self._coming_or_going:
            await self._store.keep({_KEYS_OF_NOTHING: True}, firm=True)
            await self._vault.keep(keys)
            await self._vault.keep_door(door)
            await asyncio.to_thread(self._mark.set)
            async with self._turn:
                info = self.name
                await self._store.begin_anew(
                    {
                        _LINK: about.to_json(), "roster": roster, "purses": self._account.to_json(),
                        _NAME: [info.name, info.model, info.app],
                        _PAST: shared_json.to_json(self._past) or None,
                    }
                )  # fmt: skip
                self._keys, self._door, self._word = keys, door, ""
                self._drive(about, Shared())
        self._changed()

    async def let_in(self, arrival: Arrival, relay: str, door: str) -> Admission:
        """The person has said yes. If this Mac is in no link at this relay, it founds one first.

        Raises :class:`NotLetIn`, ``KeychainSilent`` or ``StorageError``.
        """

        self._letting_in += 1
        try:
            if not self.belongs or self.relay != relay:
                await self._found(relay, door)
            return await self._let_in(arrival)
        finally:
            self._letting_in -= 1
            await self._if_alone()

    async def _let_in(self, arrival: Arrival) -> Admission:
        from cortex.link.meeting import Admission

        driver, card, info = self._open_one, arrival.card, arrival.info
        driver.refused.pop(card.mac, None)
        driver.unreached = ""
        try:
            async with asyncio.timeout(LETTING_IN_WITHIN):
                driver.dial_now()
                await driver.until(lambda node: driver.is_up or bool(driver.unreached))
                if not driver.is_up:
                    raise NotLetIn(driver.unreached)
                await driver.do(lambda node, _: node.link(card))
                await driver.until(
                    lambda node: card.mac in node.macs or card.mac in driver.refused
                    or not driver.is_up
                )  # fmt: skip
        except (TimeoutError, Shut, StorageError) as error:
            raise NotLetIn(driver.unreached) from error
        node = driver.node
        if node is None or card.mac not in node.macs:
            raise NotLetIn(driver.refused.get(card.mac, driver.unreached))
        named = _another_name(info.name, {mac.name for mac in self.status().macs if mac.id != card.mac})
        written = replace(info, name=named)
        await self.share(lambda _, stamp: Shared(macs={card.mac: Written(written, stamp())}))
        assert self._door is not None  # Without it nobody would be connected.
        return Admission(node.space, self.relay, self._door, node.keyring, node.roster)

    async def unlink(self, mac: str, *, has_come: bool = True) -> None:
        """Shut it out, now or as soon as the relay can be reached. One that has never come does
        not have to be told."""

        if not has_come:
            self._open_one.sent_away.add(mac)
        await self._open_one.do(lambda node, _: node.unlink(mac))

    async def leave(self) -> bool:
        """Belong to no link any more. Says whether the relay has heard of it."""

        async with self._turn:
            if (driver := self._driver) is None or self._about is None:
                return True
            if not self._about.leaving:
                about = replace(self._about, leaving=True)
                await self._store.keep({_LINK: about.to_json()}, firm=True)
                self._about = about
        self._changed()
        heard = await self._say_goodbye(driver)
        # A copy leaves nothing behind: the others list the Mac that it was copied from.
        await self._forget(driver, "" if heard or driver.barred == "copied" else "not told")
        return heard

    async def _say_goodbye(self, driver: Driver) -> bool:
        if driver.barred:
            return False
        with contextlib.suppress(Shut, StorageError, TimeoutError):
            async with asyncio.timeout(GOODBYE_WITHIN):
                await driver.until(lambda node: True)
                await driver.do(lambda node, now: node.leave(now))
                driver.dial_now()
                await driver.has_left.wait()
                return True
        return False

    async def _forget(self, driver: Driver, word: str = "") -> None:
        """This link is over for this Mac. ``word`` is for the person to read."""

        async with self._coming_or_going:
            async with self._turn:
                if self._driver is not driver:
                    return  # Somebody was faster, and there may be another link by now.
                kept, _ = await self._store.load()
                past = _of_others(self.known(), self.mac)
                info = self.name
                await self._store.begin_anew(
                    {
                        "purses": kept.get("purses"), _PAST: shared_json.to_json(past) or None,
                        _NAME: [info.name, info.model, info.app],
                        _WORD: [word, self._clock.unix_ms()] if word else None,
                        _KEYS_OF_NOTHING: True,
                    }
                )  # fmt: skip
                self._account.remember(kept.get("purses"))
                driver.stop()
                self._about = self._driver = self._keys = self._door = None
                self._past, self._name, self._word = past, info, word
            await asyncio.to_thread(self._mark.remove)
            await self._remove_the_keys()
        self._news.put_nowait(Ended())
        self._changed()

    async def _tidy_the_keychain(self) -> None:
        """An earlier process was cut off in the middle of a beginning or an end."""

        async with self._coming_or_going:
            if self._about is None:
                await self._remove_the_keys()

    async def _remove_the_keys(self) -> None:
        try:
            await self._vault.forget()
            await self._store.keep({_KEYS_OF_NOTHING: None})
        except (KeychainSilent, StorageError):
            logger.warning("The keys of a link that is over go with the next start")

    async def _if_alone(self) -> None:
        """A link with one Mac in it is none. The relay may forget it, if it has ever heard of it,
        unless somebody was shut out who does not know: they are to be told when they come."""

        driver, node = self._driver, self._node
        if driver is None or node is None or len(node.macs) > 1:
            return
        if self._letting_in or not self.belongs:
            return
        gone = node.membership.roster.ended.keys()
        if driver.is_unheard_of or gone - node.state.left.keys() - driver.sent_away:
            await self._forget(driver)
        else:
            await self.leave()
            self.put_the_word_away()  # Nobody is left who could still list this one.

    # -- keys, and troubles that somebody has seen to --------------------------

    async def _build(self) -> Node:
        """From the keys and the disk. Whoever calls it holds the turn."""

        from cortex.link.node import Node

        if (about := self._about) is None:
            raise Barred("lost")
        if self._keys is None:
            keys = await self._vault.keys(about.mac)
            if isinstance(keys, str):
                raise Barred({"silent": "keychain", "gone": "lost", "a copy": "copied"}[keys])
            try:
                self._door = await self._vault.door()
            except KeychainSilent as error:
                raise Barred("keychain") from error
            self._keys = keys
        kept, damaged = await self._store.load()
        if damaged:
            raise Barred("lost")
        if not self._mark.is_there():
            # This was put back from a backup, and what was used since then stands nowhere.
            self._account.forget_everything()
            kept["purses"] = self._account.to_json()
            await self._store.keep({"purses": kept["purses"]})
            await asyncio.to_thread(self._mark.set)
        speaks, apart = self._manner
        try:
            return Node(
                space=about.space, audience=about.relay, identity=self._keys.identity,
                keyring=self._keys.keyring, kept=kept, now=self._now(), limits=self._account.limits,
                alone="share" if apart else "quiet", speaks=speaks,
                request_ceiling=MOST_FOR_ONE_REQUEST, boot=self._clock.machine_boot,
            )  # fmt: skip
        except (ValueError, LookupError, TypeError) as error:
            logger.warning("What was written down of the link says nothing: %s", type(error).__name__)
            raise Barred("lost") from error

    async def use_door_key(self, key: str) -> None:
        """The relay has another one now. Raises ``KeychainSilent``."""

        await self._vault.keep_door(key)
        self._door = key
        self.try_again()

    def try_again(self) -> None:
        """Whatever was in the way may not be any more."""

        if self._driver is not None:
            self._driver.connecting, self._driver.unreached = True, ""
            self._driver.try_again()
        self._changed()

    def put_the_word_away(self) -> None:
        self._word = ""

    # -- the Mac around it -----------------------------------------------------

    def look_now(self) -> None:
        """Somebody is back, a pause is over, or the clock was set."""

        if self._driver is not None:
            self._driver.look_now()

    async def falls_asleep(self) -> None:
        """macOS says so. The floor and the shares go back before the lid is closed."""

        if self._driver is not None:
            with contextlib.suppress(Shut, StorageError, TimeoutError):
                async with asyncio.timeout(CLOSES_WITHIN):
                    await self._driver.fall_asleep()

    def is_awake(self) -> None:
        """The screen is on again."""

        if self._driver is not None:
            self._driver.wake_up()

    async def close(self) -> None:
        """Cortex ends. Whatever was still to be said has a second for it. Whoever cancels
        :meth:`run` then hangs up."""

        if self._driver is not None:
            with contextlib.suppress(Shut, StorageError, TimeoutError):
                async with asyncio.timeout(CLOSES_WITHIN):
                    await self._driver.fall_asleep()
                    await self._driver.everything_is_told()


class _Account:
    """What this Mac has used of the two limits, while there is no node that would keep it. It is
    written down as a node does it, so that each goes on where the other has stopped."""

    def __init__(self, clock: Clock) -> None:
        self.limits: dict[str, int | None] = {INTERRUPTIONS: 0, MONEY: 0}
        """Until somebody has said what they are, nothing may be used."""
        self._clock = clock
        self._purses = _purses()
        self._by_the_wall = False

    def remember(self, kept: Mapping[str, Any] | None, *, sound: bool = True) -> None:
        self._purses, self._by_the_wall = _purses(), False
        if not sound:
            self.forget_everything()
        elif kept is not None:
            boot = self._clock.machine_boot
            for name, purse in self._purses.items():
                purse.remember(kept[name], self._elapsed(kept), self._steady())
            self._by_the_wall = kept["boot"] != boot or bool(kept.get("by the wall"))

    def to_json(self) -> dict[str, Any]:
        steady = self._steady()
        return {
            "boot": self._clock.machine_boot, "wall": self._clock.unix_ms(), "steady": steady,
            "by the wall": self._by_the_wall,
            **{name: purse.to_json(steady) for name, purse in self._purses.items()},
        }  # fmt: skip

    def _elapsed(self, kept: Mapping[str, Any]) -> int | None:
        """How long ago this was written, or ``None`` if nobody can tell.

        After a new start of the Mac only the clock on the wall knows how long it was off, unless
        it was set back meanwhile.
        """

        boot = self._clock.machine_boot
        if boot and kept["boot"] == boot:
            return max(0, self._steady() - int(kept["steady"]))
        off_for = self._clock.unix_ms() - int(kept["wall"])
        return off_for if off_for >= 0 else None

    def may_speak(self) -> Verdict:
        may = self.left(INTERRUPTIONS) >= 1
        return Verdict(may, "" if may else "enough")

    def take(self, name: str, units: int, *, its_share: bool = False) -> bool:
        """``its_share``: of what all Macs have together, only what this one has in hand."""

        whole = None if its_share else self._whole(name)
        return self._purses[name].spend(units, self._steady(), whole)

    def left(self, name: str, *, its_share: bool = False) -> int:
        """What :meth:`take` would still give."""

        return self._purses[name].left(self._steady(), None if its_share else self._whole(name))

    def give_back(self, name: str, units: int) -> None:
        self._purses[name].correct(units, 0, self._steady())

    def correct(self, reserved: int, micros: int) -> None:
        self._purses[MONEY].correct(reserved, micros, self._steady())

    def recent(self, name: str) -> int:
        return self._purses[name].recent(self._steady())

    def forget_everything(self) -> None:
        """Nobody knows what was used, so all of it was."""

        for name, purse in self._purses.items():
            purse.forget_everything(self.limits[name] or 0, self._steady())

    def _whole(self, name: str) -> int:
        limit = self.limits[name]
        return _NO_LIMIT if limit is None else limit

    def _steady(self) -> int:
        return self._clock.continuous_ns() // 1_000_000


def _purses() -> dict[str, Purse]:
    return two_purses(request_ceiling=MOST_FOR_ONE_REQUEST)


def _read(kept: Mapping[str, Any] | None) -> Shared:
    """What was kept, or nothing if it says nothing."""

    try:
        return shared_json.from_json(kept or {})
    except shared_json.Unreadable:
        return Shared()


def _of_others(shared: Shared, me: str) -> Shared:
    """Their part of the days. What was agreed on for all of them stands where it always does."""

    return Shared(
        sessions={name: s for name, s in shared.sessions.items() if not name.startswith(me)},
        stretches={key: end for key, end in shared.stretches.items() if key[0] != me},
        marks={key: kind for key, kind in shared.marks.items() if key[0] != me},
        macs={mac: info for mac, info in shared.macs.items() if mac != me},
    )  # fmt: skip


def _in_order(macs: list[Known]) -> list[Known]:
    return sorted(macs, key=lambda mac: (mac.name.casefold(), mac.id))


def _another_name(name: str, taken: set[str]) -> str:
    """So that nobody has two Macs of one name: ``Mac Studio 2``."""

    known = {other.casefold() for other in taken}
    names = [name, *(f"{name} {number}" for number in range(2, len(taken) + 3))]
    return next(each for each in names if each.casefold() not in known)


__all__ = [
    "MOST_FOR_ONE_REQUEST", "About", "Ended", "Known", "LinkService", "NotLetIn", "Status",
]  # fmt: skip
