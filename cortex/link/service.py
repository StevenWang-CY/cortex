"""The link of this Mac, as the rest of Cortex sees it.

It is there whether or not this Mac is linked to another, because it also keeps account of the
two limits: how often Cortex may speak in an hour, and what it may spend in a day. For a Mac by
itself that is all it does. It then opens nothing: no Keychain, no socket and no timer, and what
is large is not even loaded.

What there is to know about a link that this Mac takes part in is with its :class:`Driver`, for as
long as there is one. Here is how a link begins and how it ends, in an order that can be cut off
anywhere:

*   **Beginning.** A link has two Macs from its first moment on: whoever founds one writes nothing
    down before the other Mac has its keys. Then the keys come first, then the mark beside the
    database, then everything else in one transaction. Keys without a link mean nothing, and the
    next start removes them. A link without keys could never be opened.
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
from collections.abc import Awaitable, Callable, Mapping, Set
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, NoReturn, TypeVar

from cortex.application.clock import Clock
from cortex.libs.ports.spending import NotKept, Spent, Verdict
from cortex.libs.utils import hardware
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link import shared_json
from cortex.link.account import MOST_FOR_ONE_REQUEST, RECORD, Account
from cortex.link.connection import Patience
from cortex.link.driver import Barred, Driver, Opened, Shut, Surroundings, Told
from cortex.link.outcome import Belonging, Instant, LeftOff, Outcome, Trouble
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

T = TypeVar("T")

GOODBYE_WITHIN: Final = 5.0
LETTING_IN_WITHIN: Final = 12.0
CLOSES_WITHIN: Final = 1.0
"""Seconds. Whoever has pressed something waits for twenty, so the reason has to come before."""
_A_MOMENT: Final = 1.0
"""Seconds in which there is another node, if one can be made at all."""
_SHARE_COMES_WITHIN: Final = 3.0
"""Seconds. Whoever has just come to this Mac may press something before it has its share."""
SPOKE: Final = "suggestion"
"""All that the others hear about why Cortex spoke. The rest stays on this Mac."""
MARK: Final = "linked-here"
"""The name of an empty file beside the database."""

_LINK, _PAST, _NAME, _WORD = "service/link", "service/past", "service/name", "service/word"
_KEYS_OF_NOTHING: Final = "service/keys of nothing"
"""What is written down beside the records of the node, which has names of its own for those. The
last one says that there may be keys in the Keychain that belong to no link."""
_NAMELESS: Final = "Another Mac"
_WORD_LASTS_MS: Final = 7 * DAY_MS
"""That a link has ended is worth a word for so long."""
_IN_THE_WAY: Final = ("relay differs", "clocks disagree", "kept back", "needs update", "broken entry")
"""Troubles of a link that is connected, the worst first."""


HandOver = Callable[["Admission"], Awaitable[bool]]


class NotLetIn(Exception):
    """The other Mac does not belong now, and nothing has changed. ``why`` is a word of the relay,
    or of the way there, or nothing. ``gone``: it has not waited for its keys."""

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
    forgets: bool = False
    """And nothing of what the others had told is to stay here."""
    brought: bool = False
    """The others have been told what was known here before."""
    names: Mapping[str, str] = field(default_factory=dict)
    """What the person calls each of them, for as long as nobody can open what they have said."""

    def to_json(self) -> dict[str, Any]:
        return {
            "space": self.space, "mac": self.mac, "relay": self.relay, "leaving": self.leaving,
            "forgets": self.forgets, "brought": self.brought, "names": dict(self.names),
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
        self._account = Account(self._store, clock)
        self._manner = True, False

        self._about: About | None = None
        """Also of a link that is switched off."""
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
        self._account.take_up(kept, damaged)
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
        else:
            self._about = About(**link)
            if self.enabled:
                self._drive(self._about, _known(kept))
        if not self.enabled:
            self._word = "switched off"
        return RECORD in kept or RECORD in damaged

    def _drive(self, about: About, state: Shared) -> None:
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
                    # Whoever is just leaving was not shut out, only the others were faster.
                    await self._forget(self._driver, "unlinked" if self.belongs else "")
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
        """This Mac belongs to a link, whether or not it can take part in it now. To one that is
        switched off it does not."""

        return self._driver is not None and self._about is not None and not self._about.leaving

    @property
    def has_one(self) -> bool:
        """There is a link here, also one that is switched off."""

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
        return self._names.get(mac, "") if info is None else info.value.name

    @property
    def _names(self) -> Mapping[str, str]:
        return {} if self._about is None else self._about.names

    def let_in_here(self) -> dict[str, str]:
        """What the Macs are to be called that nobody has named to the others yet. They wait for
        that: whatever this Mac has written before it is what they have to read first."""

        return {mac: self._names[mac] for mac in self.others() & self._names.keys()
                if mac not in self.state.macs}  # fmt: skip

    @property
    def name(self) -> MacInfo:
        """This Mac, for the others. Any of them may have found another name for it."""

        shared, own = self.state.macs.get(self.mac), self._name or MacInfo("This Mac")
        return own if shared is None else replace(own, name=shared.value.name)

    def status(self) -> Status:
        node, driver, trouble = self._node, self._driver, self._trouble()
        me = Known(self.mac or "here", self.name.name, here=True)
        if driver is None or not self.belongs:
            return Status((me,), trouble=trouble)
        if node is None:
            others = [
                Known(mac, name or _NAMELESS) for mac, name in self._names.items() if mac != self.mac
            ]
            return Status(
                (me, *_in_order(others)), self.relay, trouble=trouble, since=driver.apart_since
            )  # fmt: skip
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
            connecting=self._is_connecting,
            unsent=node.unsent, trouble=trouble,
            since=None if up else driver.apart_since,
        )  # fmt: skip

    @property
    def _is_connecting(self) -> bool:
        """It is just trying, so nobody can say yet that the others cannot be reached."""

        driver = self._driver
        if driver is None or driver.is_up or driver.barred:
            return False
        return driver.connecting and self.is_known_at(self.relay)

    def _trouble(self) -> tuple[str, str, str] | None:
        """The one that is in the way of the others. What is wrong with a link that is just being left
        is no matter any more."""

        if (driver := self._driver) is None or not self.belongs:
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

    async def speak(self) -> Verdict:
        def with_it(node: Node, now: Instant) -> tuple[Verdict, Outcome]:
            found, out = node.speak(SPOKE, now)
            return Verdict(found.may, found.why), out

        async def without() -> Verdict:
            if self._waits_for_the_others:
                return Verdict(False, "out of touch")
            may = await self._account.take(INTERRUPTIONS, 1)
            return Verdict(may, "" if may else "enough")

        try:
            return await self._use(with_it, without)
        except StorageError:
            return Verdict(False, "not kept")

    def fits(self, micros: int) -> Verdict:
        if self._node is not None:
            left = self._node.left(MONEY, self._now())
        else:
            left = self._account.left(MONEY, its_share=self._waits_for_the_others)
        if max(1, micros) <= left:
            return Verdict(True)
        spent, driver = self.spent(), self._driver
        is_full = spent.limit is not None and spent.micros + max(1, micros) > spent.limit
        if driver is None or is_full:
            return Verdict(False, "enough")
        it_may_come = driver.is_up or self._is_connecting
        return Verdict(False, "not yet" if it_may_come else "out of touch")

    async def reserve(self, micros: int) -> bool:
        if await self._take_of_its_share(micros):
            return True
        if self.fits(micros).why != "not yet":
            return False
        await self._until_it_fits(micros)
        return await self._take_of_its_share(micros)

    async def _until_it_fits(self, micros: int) -> None:
        """The share follows the person, and they are here now."""

        self.look_now()
        with contextlib.suppress(Shut, TimeoutError):
            async with asyncio.timeout(_SHARE_COMES_WITHIN):
                await self._open_one.until(
                    lambda node: max(1, micros) <= node.left(MONEY, self._now())
                )

    async def _take_of_its_share(self, micros: int) -> bool:
        try:
            return await self._use(
                lambda node, now: node.reserve(micros, now),
                lambda: self._account.take(
                    MONEY, max(1, micros), its_share=self._waits_for_the_others
                ),
            )
        except StorageError as error:
            raise NotKept from error

    async def settle(self, reserved: int, micros: int) -> None:
        if self._driver is not None and not self._driver.barred:
            # Only a node can tell the others what it has cost.
            with contextlib.suppress(Shut, TimeoutError):
                async with asyncio.timeout(_A_MOMENT):
                    await self._driver.until(lambda node: True)
        try:
            await self._use(
                lambda node, now: (None, node.settle(reserved, micros, now)),
                lambda: self._account.correct(max(1, reserved), micros),
            )
        except StorageError as error:
            # What was set aside stays set aside, and that is the most it can have been.
            logger.warning("What something has cost was not written down: %s", type(error).__name__)

    async def _use(
        self,
        with_it: Callable[[Node, Instant], tuple[T, Outcome]],
        without: Callable[[], Awaitable[T]],
    ) -> T:
        """Have whoever keeps the two limits at this moment do something: the node, if there is one.
        It may go at any time, and another one may be there a moment later."""

        while True:
            if (driver := self._driver) is not None and driver.node is not None:
                with contextlib.suppress(Shut):
                    return await driver.act(with_it)
            async with self._turn:
                if self._node is None:
                    return await without()

    async def take_over(self, micros: int) -> None:
        """An earlier version of Cortex has spent so much today. Raises ``StorageError``."""

        async with self._turn:
            await self._account.correct(0, micros)

    def spent(self) -> Spent:
        """On all Macs together, as far as this one has heard."""

        here, limit = self._account.spent(), self._account.limits[MONEY]
        if not self._waits_for_the_others:
            return Spent(here, limit)
        everywhere = self.state.spent_since(self._clock.unix_ms() - DAY_MS)
        if self._node is None:
            # Some of what was spent here may not stand in there yet.
            everywhere = max(everywhere, here)
        shared = self.state.limits.get(MONEY)
        return Spent(everywhere, limit if shared is None else shared.value)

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

    # -- what the person or Cortex does ----------------------------------------
    #
    # Each of these raises Shut or StorageError if it could not be written down.

    async def pause(self, name: str, pause: Pause, *, left: int | None = None) -> None:
        """``left``: so many milliseconds of it, if it was made some time ago."""

        await self._open_one.do(lambda node, now: node.pause(name, pause, now, left=left))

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

    async def left_off(self, workspace: Mapping[str, Any] | None) -> bool:
        """Offer what is open here to the others, or take the offer back. Says whether the relay has
        it like that. If it cannot be told now, nobody tells it later."""

        def work(node: Node, now: Instant) -> tuple[bool, Outcome]:
            out = Outcome() if node.offers == workspace else node.left_off(workspace, now)
            return node.offers == workspace, out

        return await self._open_one.act(work)

    @property
    def offers(self) -> Mapping[str, Any] | None:
        """What the others can go on with that was open here, as far as this Mac knows."""

        return None if self._node is None else self._node.offers

    @property
    def may_offer(self) -> bool:
        """Somebody is at this Mac, and the others can be told what is open here."""

        return self._node is not None and self._node.may_offer(self._now())

    def offered(self) -> LeftOff | None:
        """Where the person left off on another Mac, while that is still today's news."""

        return None if self._node is None else self._node.offered(self._now())

    @property
    def speaks(self) -> bool:
        """The person is at this Mac, as far as all of them know."""

        return self._node is not None and self._node.floor.held(self._now().steady_ms)

    @property
    def is_elsewhere(self) -> bool:
        """The person is at another Mac, as far as all of them know."""

        node, driver = self._node, self._driver
        if node is None or driver is None or not driver.is_up:
            return False
        return node.floor.holder not in (None, self.mac)

    def label(self, name: str) -> str:
        """What something is called between the Macs of this link. To anybody else it says nothing."""

        return "" if self._node is None else self._node.keyring.label(name)

    async def forget_everything(self) -> None:
        """Whatever was before this moment goes: here at once, and on the other Macs as soon as they
        hear of it. While nobody can get at the keys, or linking is switched off, that is written
        down for the next node. Raises ``StorageError``, and then nothing has gone."""

        def with_it(node: Node, now: Instant) -> tuple[None, Outcome]:
            out = node.forget_everything(now)
            out.keep[_PAST] = None
            return None, out

        await self._use(with_it, self._forget_everything_without_a_node)
        self._past = Shared()

    async def _forget_everything_without_a_node(self) -> None:
        kept, damaged = await self._store.load()
        if self._about is None:
            # Whatever else stands there is left of a link that nobody can name any more.
            self._account.take_up(kept, damaged)
            own = {name: kept.get(name) for name in (_NAME, _WORD, _KEYS_OF_NOTHING)}
            await self._store.begin_anew({RECORD: self._account.to_json(), **own})
            return
        from cortex.link.books import forget_everything_without_keys

        records = forget_everything_without_keys(kept, self._about.mac, self._now())
        await self._heed({**records, _PAST: None}, kept, damaged)

    async def forget(self, first: int, until: int) -> int:
        """Whatever began between these two moments goes, one day for example: here at once, and on the
        other Macs as soon as they hear of it. Of a day that goes on that is what has happened so far.
        Returns when that ends. Raises ``StorageError``, and then nothing has gone."""

        gone = Shared(forgotten={(first, until): 0})

        def of_before() -> dict[str, Any]:
            return {_PAST: shared_json.to_json(self._past.heeding(gone)) or None}

        def with_it(node: Node, now: Instant) -> tuple[int, Outcome]:
            end, out = node.forget(first, until, now)
            out.keep |= of_before()
            return end, out

        async def without() -> int:
            if self._about is None:
                await self._store.keep(of_before(), firm=True)
                return min(until, self._now().wall_ms + 1)
            from cortex.link.books import forget_without_keys

            kept, damaged = await self._store.load()
            end, records = forget_without_keys(kept, self._about.mac, first, until, self._now())
            await self._heed(records | of_before(), kept, damaged)
            return end

        end = await self._use(with_it, without)
        self._past = self._past.heeding(gone)
        return end

    async def _heed(
        self, records: Mapping[str, Any], kept: Mapping[str, Any], damaged: Set[str]
    ) -> None:
        """Write down what is to be forgotten, for the next node."""

        broken = dict.fromkeys(damaged - {RECORD, _LINK})
        await self._store.keep({**broken, **records}, firm=True)
        if self._driver is not None:
            self._driver.state = _known({**kept, **records})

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
        """This Mac, for all of them. Raises ``Shut`` if there is no node that could tell them: what
        they call it goes before what it calls itself."""

        info = replace(self.name, name=name, app=self._app)
        if self.belongs:
            await self.share(lambda _, stamp: Shared(macs={self.mac: Written(info, stamp())}))
        async with self._turn:
            await self._store.keep({_NAME: [info.name, info.model, info.app]})
            self._name = info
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

    def is_known_at(self, relay: str) -> bool:
        """Whether this Mac is in a link that goes on at this relay. It does not at one that has lost its
        memory, or was put back from an old copy: that one may know none of these Macs, or not all, or
        have less of what they wrote than they have kept."""

        if self._driver is None or not self.belongs or self.relay != relay:
            return False
        return "relay differs" not in self._driver.troubles

    async def join(self, admission: Admission, keys: Keys) -> None:
        """Take part in the link that this Mac was let into, in place of the one it was in.

        Raises ``KeychainSilent`` or ``StorageError``.
        """

        about = About(admission.space, keys.identity.mac, admission.relay)
        await self._begin(about, keys, admission)

    async def let_in(self, arrival: Arrival, relay: str, door: str, hand_over: HandOver) -> None:
        """The person has said yes. ``hand_over`` gives the other Mac what it needs, and says whether
        it was still there to take it. If this Mac is in no link that is known at this relay, the two
        found one.

        Raises :class:`NotLetIn`, ``KeychainSilent`` or ``StorageError``.
        """

        if not self.is_known_at(relay):
            await self._found(arrival, relay, door, hand_over)
            return
        self._letting_in += 1
        try:
            await self._take_in(arrival, hand_over)
        finally:
            self._letting_in -= 1
            await self._if_alone()

    async def _take_in(self, arrival: Arrival, hand_over: HandOver) -> None:
        """One more in the link that there is."""

        driver, mac = self._open_one, arrival.card.mac
        admission = await _add(driver, arrival, self.relay, self._door or "")
        info = replace(arrival.info, name=self._free_name(arrival))
        await self.share(lambda _, stamp: Shared(macs={mac: Written(info, stamp())}))
        if not await _has_it(driver, mac, hand_over(admission)):
            # It does not know that it belongs, and will never come.
            driver.need_not_be_told.add(mac)
            await driver.do(lambda node, _: node.unlink(mac))
            raise NotLetIn("gone")

    async def _found(
        self, arrival: Arrival, relay: str, door: str, hand_over: HandOver
    ) -> None:
        """Begin a link of two, in place of the one that this Mac was in.

        Until the other Mac has its keys the new link is known to the relay and to this process, and
        stands on no disk. So if it is gone by then, nothing has changed here. If this process ends
        in the moment after that, the other Mac waits for nobody, and is let in once more.
        """

        from cortex.link.envelope import Identity, Keyring, new_id
        from cortex.link.node import Node
        from cortex.link.roster import found

        await self.find_out_its_name()
        await self._vault.door()  # Before anything else: does the Keychain answer at all?
        keys, space = Keys(Identity.create(), Keyring.create()), new_id()
        shelf = _InMemory({"roster": [found(keys.identity)]})

        async def build() -> Node:
            return Node(
                space=space, audience=relay, identity=keys.identity, keyring=keys.keyring,
                kept=shelf.records, now=self._now(), limits={}, speaks=False,
            )  # fmt: skip

        async def nobody_listens() -> None: ...

        driver = Driver(
            relay, space, shelf, self._clock,
            # For this link nobody is at this Mac yet. So it asks for nothing.
            Surroundings(
                idle=lambda: None, paused=lambda: False, door=lambda: door, build=build,
                speaks=lambda: (False, False),
            ),
            state=Shared(), turn=asyncio.Lock(), tell=lambda news: None, told=nobody_listens,
            changed=lambda: None, patience=self._patience,
        )  # fmt: skip
        goes_on = asyncio.create_task(driver.run(), name="cortex-link-founds")
        try:
            admission = await _add(driver, arrival, relay, door)
            if not await _has_it(driver, arrival.card.mac, hand_over(admission)):
                await _take_back(driver, arrival.card.mac)
                raise NotLetIn("gone")
        finally:
            driver.stop()
            await goes_on
        names = {arrival.card.mac: self._free_name(arrival, alone=True)}
        await self._begin(About(space, keys.identity.mac, relay, names=names), keys, admission)

    def _free_name(self, arrival: Arrival, *, alone: bool = False) -> str:
        """What the other Mac says it is called, unless that is taken."""

        there = self.status().macs[:1] if alone else self.status().macs
        return _another_name(
            arrival.info.name, {mac.name for mac in there if mac.id != arrival.card.mac}
        )

    async def _begin(self, about: About, keys: Keys, admission: Admission) -> None:
        await self.find_out_its_name()
        await self._vault.door()  # Before anything ends: does the Keychain answer at all?
        if self._about is not None:
            await self.leave()
        async with self._coming_or_going:
            await self._store.keep({_KEYS_OF_NOTHING: True}, firm=True)
            await self._vault.keep(keys)
            await self._vault.keep_door(admission.door)
            await asyncio.to_thread(self._mark.set)
            async with self._turn:
                info = self.name
                await self._store.begin_anew(
                    {
                        _LINK: about.to_json(), "roster": admission.roster,
                        RECORD: self._account.to_json(),
                        _NAME: [info.name, info.model, info.app],
                        _PAST: shared_json.to_json(self._past) or None,
                    }
                )  # fmt: skip
                self._about, self._keys, self._door, self._word = about, keys, admission.door, ""
                self._drive(about, Shared())
        self._changed()

    async def unlink(self, mac: str) -> None:
        """Shut it out, now or as soon as the relay can be reached."""

        await self._open_one.do(lambda node, _: node.unlink(mac))

    async def leave(self, *, forget: bool = False) -> bool:
        """Belong to no link any more. Says whether the relay has heard of it. ``forget``: nor is
        anything to stay here of what the other Macs had told."""

        async with self._turn:
            driver, about = self._driver, self._about
            if about is not None:
                self._about = replace(about, leaving=True, forgets=forget or about.forgets)
                if self._about != about:
                    try:
                        await self._store.keep({_LINK: self._about.to_json()}, firm=True)
                    except StorageError:
                        self._about = about
                        raise
        if about is None:
            if forget:
                await self.forget_everything()
            return True
        self._changed()
        heard = driver is not None and await self._say_goodbye(driver)
        # A copy leaves nothing behind: the others list the Mac that it was copied from. And where the
        # relay has forgotten the link, nobody there can be told, or do anything about it.
        no_matter = driver is not None and (
            driver.barred == "copied" or "relay differs" in driver.troubles
        )
        await self._forget(driver, "" if heard or no_matter else "not told")
        return heard

    async def _say_goodbye(self, driver: Driver) -> bool:
        """Says whether it is with the relay, or the others have this Mac off their list already. A
        relay that knows this link no longer says so, and that is an answer as well."""

        if driver.barred:
            return False
        answers = {"relay differs", "unlinked"}
        with contextlib.suppress(Shut, StorageError, TimeoutError):
            async with asyncio.timeout(GOODBYE_WITHIN):
                await driver.until(lambda node: True)
                await driver.do(lambda node, now: node.leave(now))
                driver.troubles.pop("relay differs", None)
                driver.dial_now()
                await driver.until(
                    lambda node: driver.has_left.is_set() or not answers.isdisjoint(driver.troubles)
                )
        return driver.has_left.is_set() or "unlinked" in driver.troubles

    async def _forget(self, driver: Driver | None, word: str = "") -> None:
        """This link is over for this Mac. ``word`` is for the person to read."""

        async with self._coming_or_going:
            async with self._turn:
                if self._driver is not driver or self._about is None:
                    return  # Somebody was faster, and there may be another link by now.
                self._account.take_up(*await self._store.load(RECORD))
                past = Shared() if self._about.forgets else _of_others(self.known(), self.mac)
                info = self.name
                await self._store.begin_anew(
                    {
                        RECORD: self._account.to_json(), _PAST: shared_json.to_json(past) or None,
                        _NAME: [info.name, info.model, info.app],
                        _WORD: [word, self._clock.unix_ms()] if word else None,
                        _KEYS_OF_NOTHING: True,
                    }
                )  # fmt: skip
                if driver is not None:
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
        """A link with one Mac in it is none. The relay may forget it, unless somebody was shut out
        who does not know: they are to be told when they come."""

        driver, node = self._driver, self._node
        if driver is None or node is None or len(node.macs) > 1:
            return
        if self._letting_in or not self.belongs:
            return
        gone = node.membership.roster.ended.keys()
        if gone - node.state.left.keys() - driver.need_not_be_told:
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
        kept, damaged = await self._store.load()
        self._account.take_up(kept, damaged)
        if self._keys is None:
            locked = Barred("keychain", self._vault.says_more_now)
            keys = await self._vault.keys(about.mac)
            if keys == "silent":
                raise locked
            if isinstance(keys, str):
                raise Barred({"gone": "lost", "a copy": "copied"}[keys])
            try:
                self._door = await self._vault.door()
            except KeychainSilent as error:
                raise locked from error
            self._keys = keys
        if damaged:
            raise Barred("lost")
        if not self._mark.is_there():
            # This was put back from a backup, and what was used since then stands nowhere.
            self._account.count_all_as_used()
            kept[RECORD] = self._account.to_json()
            await self._store.keep({RECORD: kept[RECORD]})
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
        """Cortex ends. Whatever was still to be said has a second for it, and so has a link that is
        just being left. Whoever cancels :meth:`run` then hangs up."""

        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(CLOSES_WITHIN):
                if self._driver is not None:
                    with contextlib.suppress(Shut, StorageError):
                        await self._driver.fall_asleep()
                        await self._driver.everything_is_told()
                await self._news.join()


class _InMemory:
    """Where the records of a link stand that is not certain yet."""

    def __init__(self, records: Mapping[str, Any]) -> None:
        self.records = dict(records)

    async def keep(self, records: Mapping[str, Any]) -> None:
        self.records |= records
        self.records = {name: record for name, record in self.records.items() if record is not None}


async def _add(driver: Driver, arrival: Arrival, relay: str, door: str) -> Admission:
    """Put another Mac on the list of those who belong. Raises :class:`NotLetIn`."""

    from cortex.link.meeting import Admission

    card = arrival.card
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
                lambda node: card.mac in node.macs or card.mac in driver.refused or not driver.is_up
            )
    except (TimeoutError, Shut, StorageError) as error:
        raise NotLetIn(driver.unreached) from error
    node = driver.node
    if node is None or card.mac not in node.macs:
        raise NotLetIn(driver.refused.get(card.mac, driver.unreached))
    return Admission(node.space, relay, door, node.keyring, node.roster)


async def _has_it(driver: Driver, mac: str, handing: Awaitable[bool]) -> bool:
    """Whether the other Mac got what it needs. The relay says only if it did not, so to be certain of
    that takes a moment. But a Mac that comes into the link has its keys on its disk."""

    handed = asyncio.ensure_future(handing)
    comes = asyncio.ensure_future(driver.until(lambda node: mac in node.here))
    try:
        await asyncio.wait({handed, comes}, return_when=asyncio.FIRST_COMPLETED)
        return (comes.done() and comes.exception() is None) or await handed
    finally:
        for waiting in (handed, comes):
            waiting.cancel()
        await asyncio.gather(handed, comes, return_exceptions=True)


async def _take_back(driver: Driver, mac: str) -> None:
    """Nothing comes of this link. The relay may forget it, and if it cannot be reached now it keeps
    two statements that mean nothing to anybody."""

    with contextlib.suppress(Shut, StorageError, TimeoutError):
        async with asyncio.timeout(GOODBYE_WITHIN):
            await driver.do(lambda node, _: node.unlink(mac))
            await driver.until(lambda node: len(node.macs) == 1)
            await driver.do(lambda node, now: node.leave(now))
            await driver.has_left.wait()


def _known(kept: Mapping[str, Any]) -> Shared:
    """What this Mac goes by as long as there is no node, or nothing if it cannot be read."""

    from cortex.link.books import known_without_keys

    try:
        return known_without_keys({name: record for name, record in kept.items() if record is not None})
    except (ValueError, LookupError, TypeError):
        return Shared()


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
    "SPOKE", "About", "Ended", "Known", "LinkService", "NotLetIn", "Status",
]  # fmt: skip
