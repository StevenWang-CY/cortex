"""More that goes wrong around the desk than in ``interventions.py``.

There messages get lost and processes die. Here they live on, and that is harder: a disk
refuses one write or one read, whoever waits for an answer stops waiting, an undo fails
again and again for the same reason, the lid is closed, the person takes their consent
back, here or on another Mac, or has it erased, and somebody never returns. A connection
that is alive stays as it is. So nothing is said a second time unless the desk says it by
itself, when somebody connects and every few seconds.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

from countermand.coordinator import CLOSED, State
from countermand.journal import Change
from countermand.lab import Broken, Crash, Move, Tape, Weather, drive

from cortex.libs.schemas.intervention_transaction import (
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.services.consent.ladder import EVERYTHING, ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.tests.simulation import interventions
from cortex.tests.simulation.interventions import (
    ACCEPTED,
    CHROME,
    DESK,
    EDITOR,
    ENDS,
    GONE,
    THERE,
    CrashingStore,
    InterventionStory,
    Surface,
)

MEMORY = "memory is the disk"
VOID = "what has lost its consent goes"
PATIENT = "whoever has answered is left in peace"
PROMISES = (ACCEPTED, ENDS, GONE, MEMORY, PATIENT, THERE, VOID)

MINUTE_MS = 60_000
DAY_MS = 86_400_000
SETTLED_WITHIN_MS = 12 * MINUTE_MS
"""The longest pause between two reminders, and time for the answer."""
LOOK_EVERY_MS = 10_000
"""How often the desk looks after everything once the world is calm."""
IN_PEACE_AFTER_MS = 2 * MINUTE_MS + LOOK_EVERY_MS
"""After an answer nobody is asked again later than this, unless the person asks anew."""
FOR_EVER = 1_000_000
"""So often something stands in the way of an undo that it never works."""


class GaveUp(asyncio.CancelledError):
    """Whoever waited for the disk has stopped waiting. The process lives on."""


class FullOnce(Surface):
    """One write fails, and the program and its connection live on."""

    full = 1

    def _keep(self, change: Change) -> None:
        if self.full and not self.world.calm and self.world.tape.chance(0.2):
            self.full -= 1
            self.world.note(self.end, "the disk is full")
            raise OSError("the disk is full")
        super()._keep(change)

    def trouble(self, error: Exception) -> None:
        """Nothing was promised, so nothing has to be remembered."""


class TroubledStore(CrashingStore):
    """Its disk may refuse, and somebody may stop waiting, before and after every act."""

    trouble = 0.0
    next_write_fails = False

    async def load(self) -> InterventionTransactionJournal:
        self.may_fail("before it is read")
        journal = await super().load()
        self.may_fail("after it is read")
        return journal

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        surely, self.next_write_fails = self.next_write_fails, False
        self.may_fail("before the write", surely=surely)
        await super().commit(changed, forgotten, firm=firm)
        self.may_fail("after the write")

    def may_fail(self, where: str, *, surely: bool = False) -> None:
        if not self._world.calm and (surely or self._world.tape.chance(self.trouble)):
            error = self._world.tape.pick([OSError(where), GaveUp(where)])
            self._world.note(DESK, repr(error))
            raise error

    @property
    def disk(self) -> dict[str, str]:
        return self._disk


class Shelf:
    """Where consent is kept. It has the same troubles, and holds what was written."""

    def __init__(self, disk: TroubledStore) -> None:
        self._disk = disk
        self.text: str | None = None

    async def get_json(self, key: str) -> dict[str, Any] | None:
        self._disk.may_fail("before consent is read")
        found: dict[str, Any] | None = None if self.text is None else json.loads(self.text)
        return found

    async def set_json(self, key: str, value: dict[str, Any]) -> None:
        self._disk.may_fail("before consent is written")
        self.text = json.dumps(value)
        self._disk.may_fail("after consent is written")


class Troubled(InterventionStory):
    """The desk does what the daemon does: it looks after what is over, asks what has to
    be said to whom, and says it. Whatever fails is not repeated by anybody else."""

    store: TroubledStore
    shelf: Shelf | None = None

    def __init__(self, tape: Tape, weather: Weather) -> None:
        with patch.multiple(interventions, Surface=FullOnce, CrashingStore=TroubledStore):
            super().__init__(tape, weather)
        # Nobody but the look every few seconds sees to it that an approval ends.
        self.deadline = None
        self.never_back = tape.pick([None, None, None, CHROME, EDITOR])
        self.store.trouble = tape.pick([0.0, 0.02, 0.05])
        for surface in self.surfaces.values():
            surface.obstacles = tape.pick([0, 0, 0, 1, 2, FOR_EVER])
        self.withdrawals = tape.pick([0, 0, 0, 1, 2])
        """How often consent will still be taken back."""
        self.withdrew = False
        """It was while the change could still be undone."""
        self.holds: list[int] = []
        """The revisions of those withdrawals that have not died with a process."""
        self.can_erase = tape.chance(0.2)
        self.can_sleep = tape.chance(0.3)
        self.can_put_away = tape.chance(0.3)
        self.can_quit = tape.chance(0.3)
        if tape.chance(0.5):
            # Otherwise there would hardly ever be a change that was accepted.
            with self._calm():
                self._deliver_everything()

    def _coordinator(self) -> InterventionTransactionCoordinator:
        self.shelf = self.shelf or Shelf(self.store)
        self.policy = ConsentPolicy()
        self.ladder = ConsentLadder(self.policy, self.shelf, self.clock)
        return InterventionTransactionCoordinator(self.ladder, store=self.store, clock=self.clock)

    # -- what can happen ---------------------------------------------------

    def moves(self) -> Sequence[Move]:
        moves = list(super().moves())
        if self.withdrawals:
            moves.append(Move("consent is withdrawn", self._withdraw))
        if self.can_erase:
            moves.append(Move("consent is erased", self._erase_consent))
        if self.can_sleep:
            moves.append(Move("the lid is closed", self._sleep))
        if self.can_put_away:
            moves.append(Move("the card is put away", self._put_away))
        if self.can_quit:
            moves.append(Move("Cortex quits", self._quit))
        return moves

    def _withdraw(self) -> None:
        self.withdrawals -= 1
        kind = self.world.tape.pick(["open_url", "resume_last_active_file", "search_error"])
        scope = self.world.tape.pick([EVERYTHING, kind])
        name = f"withdrawal {self.withdrawals}"
        how: dict[str, Callable[[], Any]] = {
            "is withdrawn": lambda: self.ladder.withdraw(scope),
            "was withdrawn elsewhere": lambda: self.ladder.apply_remote_revocation(scope, name),
            "is switched off": lambda: self.ladder.switch(kind, on=False),
        }
        what = self.world.tape.pick(sorted(how))
        about = kind if what == "is switched off" else scope
        self.world.note(DESK, f"consent {what} for {about}")
        in_time = about != "search_error" and self._can_be_undone()
        stored, known = self._stored_revision(), set(self.ladder._withdrawn)
        self._at_the_desk(lambda: drive(how[what]()))
        if in_time:
            self.withdrew = True
            self.holds += [n for n in self.ladder._withdrawn if n > stored and n not in known]

    def _stored_revision(self) -> int:
        text = self.shelf.text if self.shelf else None
        return int(json.loads(text)["revision"]) if text else 0

    def _can_be_undone(self) -> bool:
        known = self.known()
        if known is None or known.stage not in (State.APPLYING, State.APPLIED):
            return False
        until = known.open_until_unix_ms
        return until is None or until > self.clock.unix_ms()

    def _erase_consent(self) -> None:
        """First everything is looked after, then it is forgotten why."""

        self.can_erase = False
        self.world.note(DESK, "consent is erased")
        self._at_the_desk(lambda: (self._close_what_is_over(), drive(self._forget_consent())))

    async def _forget_consent(self) -> None:
        assert self.shelf is not None
        async with self.ladder.forget():
            self.store.may_fail("before consent is erased")
            self.shelf.text = None
            self.store.may_fail("after consent is erased")

    def _sleep(self) -> None:
        """Nobody looks after anything meanwhile, and whatever comes first on waking comes
        first."""

        self.can_sleep = False
        asleep = self.world.tape.pick([MINUTE_MS, 10 * MINUTE_MS])
        self.world.note(DESK, f"the lid is closed for {asleep // MINUTE_MS} min")
        self.world.pass_time(asleep)
        self.clock.sleep(asleep)

    def _put_away(self) -> None:
        self.can_put_away = False
        self.world.note(DESK, "the card is put away")
        self._at_the_desk(lambda: drive(self.coordinator.put_away(self.intervention_id)))

    def _quit(self) -> None:
        self.can_quit = False

        def stop() -> None:
            for undo in drive(self.coordinator.stop()):
                self._take_back(undo)

        self._at_the_desk(stop)
        self._desk_dies()

    # -- the desk ----------------------------------------------------------

    def _at_the_desk(self, work: Callable[[], None]) -> None:
        """Whatever goes wrong is noted, and the desk goes on with the next thing."""

        try:
            work()
        except Crash:
            self._desk_dies()
        except (OSError, GaveUp):
            pass

    def _desk_dies(self) -> None:
        self.holds = [revision for revision in self.holds if revision <= self._stored_revision()]
        self.store.next_write_fails = not self.world.calm and self.world.tape.chance(0.3)
        super()._desk_dies()

    def _close_what_is_over(self) -> None:
        super()._close_what_is_over()
        for end, surface in self.surfaces.items():
            if end not in self.stale:
                self._say(surface)

    def _catch_up(self, surface: Surface) -> None:
        self._say(surface, just_connected=True)

    def _say(self, surface: Surface, **how: bool) -> None:
        news = drive(self.coordinator.what_to_say(surface.name, **how))
        for undo in news.undos:
            self._leaves_in_peace(surface, undo)
            self.world.send(DESK, surface.end, ("undo", undo), "take it back")
        for kept in news.kept:
            self._say_it_is_kept(kept, surface.end)

    # -- the promises ------------------------------------------------------

    @contextmanager
    def _calm(self) -> Iterator[None]:
        """Whoever only looks has no luck, and changes nobody's."""

        calm, self.world.calm = self.world.calm, True
        try:
            yield
        finally:
            self.world.calm = calm

    def known(self) -> InterventionTransaction | None:
        with self._calm():
            return drive(self.coordinator.get_transaction(self.intervention_id))

    def state(self) -> str:
        known = self.known()
        return known.stage.value if known else "forgotten"

    def check(self) -> None:
        with self._calm():
            super().check()
        memory = self.coordinator._memory
        if memory is not None:  # Otherwise it reads the disk before it says anything.
            believed = {name: item.model_dump_json() for name, item in memory.items()}
            if believed != self.store.disk:
                raise Broken(MEMORY, f"it believes {believed}, and the disk says {self.store.disk}")

    def _leaves_in_peace(self, surface: Surface, undo: Any) -> None:
        """Nobody is asked again about something they have long answered."""

        known = self.known()
        assert known is not None
        mine = {b.action_id for b in undo.actions if b.owner_client_instance_id == surface.name}
        said = {report.step for report in known.evidence if report.to == undo.restore_id}
        asked_since = self.clock.unix_ms() - undo.requested_at_unix_ms
        if mine <= said and asked_since > IN_PEACE_AFTER_MS:
            raise Broken(PATIENT, f"{surface.end} is asked again {asked_since // 1_000} s later")

    def finish(self) -> None:
        self.world.heal()
        if self.never_back is not None:
            self._cut(self.never_back)
        self._let_time_pass(SETTLED_WITHIN_MS, step=LOOK_EVERY_MS)
        if self.never_back is None:
            self._person_tries_until_it_is_gone()
            if State(self.state()) not in CLOSED:
                raise Broken(ENDS, f"still {self.state()} after the world healed")
        self._look_around()
        self._let_time_pass(8 * DAY_MS, step=DAY_MS)
        if self.state() not in {*CLOSED, "restore_failed", "forgotten"}:
            raise Broken(ENDS, f"still {self.state()} after more than a week")
        self._let_time_pass(8 * DAY_MS, step=DAY_MS)
        if self.state() != "forgotten":
            raise Broken(ENDS, f"nobody will ever forget that it is {self.state()}")

    def _person_tries_until_it_is_gone(self) -> None:
        """The card has a button for it. Each time it says how it went within a moment."""

        for attempt in range(5):
            if self.state() != "restore_failed":
                return
            if attempt == 3:
                for surface in self.surfaces.values():
                    surface.obstacles = 0
            self._try_again()
            self._let_time_pass(LOOK_EVERY_MS, step=LOOK_EVERY_MS)
            if self.state() == "restoring":
                raise Broken(ENDS, "everybody has answered, and the card says one moment")
        raise Broken(ENDS, "nothing stands in the way, and it cannot be taken back")

    def _let_time_pass(self, milliseconds: int, step: int) -> None:
        for _ in range(0, milliseconds, step):
            for end in sorted(self.stale - {self.never_back}):
                self.stale.discard(end)
                self._meet(self.surfaces[end])
            self._deliver_everything()
            self._advance(step)

    def _deliver_everything(self) -> None:
        while arrivals := self.world.arrivals():
            flight = self.world.tape.pick(arrivals)
            if self.never_back in self.stale and self.never_back in (flight.target, flight.source):
                self.world.receive(flight)
            else:
                self._deliver(flight)()

    def _look_around(self) -> None:
        state, known = self.state(), self.known()
        for end, surface in self.surfaces.items():
            ours = [thing.step for thing in surface.screen if not thing.changed and not thing.spared]
            if ours and state in ("failed", "restored"):
                raise Broken(GONE, f"the desk says {state}, but {ours} still stand in {end}")
        there = sum(len(surface.screen) for surface in self.surfaces.values()) + self.closed
        if state == "kept" and there != 2:
            raise Broken(THERE, f"the desk says {state}, and there are {there} of two")
        if state == "kept" and self.holds:
            raise Broken(VOID, "consent was withdrawn in time, and it stays")
        taken = known is not None and bool(known.restore_history)
        if self.store.accepted and taken and not (self.pressed or self.withdrew):
            raise Broken(ACCEPTED, f"nobody asked, and it was taken back: {state}")
