"""Whatever was asked to be taken back comes to an end, whatever goes wrong around it.

The story is told in ``trouble.py``. Only the desk can see to it that an undo is not
forgotten and that nothing hangs, because nobody else says anything a second time.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import patch

import pytest
from countermand.coordinator import Act, State, Why
from countermand.journal import Phase
from countermand.lab import Findings, Tape, Weather, drive, explore

from cortex.services.consent.ladder import ConsentLadder
from cortex.services.intervention_engine import records, reminders, transaction
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.tests.simulation import wire
from cortex.tests.simulation.interventions import ACCEPTED, CHROME, ENDS, CrashingStore
from cortex.tests.simulation.trouble import (
    DAY_MS,
    FOR_EVER,
    MEMORY,
    PATIENT,
    VOID,
    Troubled,
    TroubledStore,
)

ONE_CONNECTION = Weather(crash=0.03)
NO_PROMISES = Weather(ordered=False, duplicate=0.15, lose=0.1, crash=0.03)


@pytest.fixture(autouse=True)
def _quiet() -> Iterator[None]:
    logging.disable(logging.WARNING)
    yield
    logging.disable(logging.NOTSET)


def _look(weather: Weather, seeds: range, **options: Any) -> Findings:
    return explore(lambda tape: Troubled(tape, weather), seeds=seeds, steps=40, **options)


def _tell(findings: Findings) -> str:
    lines = []
    for failure in findings.failures.values():
        lines.append(f"{failure.promise}: {failure.detail} (seed {failure.seed})")
        lines += [f"  {n.at:>9} {n.who:>6} {n.kind:<6} {n.text}" for n in failure.notes[:60]]
    return "\n".join(lines)


@pytest.mark.parametrize("weather", [ONE_CONNECTION, NO_PROMISES], ids=["one connection", "wild"])
@pytest.mark.parametrize("part", range(2))
def test_every_undo_ends(weather: Weather, part: int) -> None:
    findings = _look(weather, range(part * 200, part * 200 + 200))
    assert findings.held, _tell(findings)


@pytest.mark.skipif(
    "CORTEX_SIMULATION_SECONDS" not in os.environ, reason="only when asked to look further"
)
def test_new_ground() -> None:
    first = int(time.time()) * 1_000
    seconds = float(os.environ["CORTEX_SIMULATION_SECONDS"])
    findings = _look(NO_PROMISES, range(first, first + 10_000_000), seconds=seconds)
    print(f"{findings.runs} runs from seed {first}")
    assert findings.held, _tell(findings)


# -- mistakes, planted one at a time ------------------------------------------


def _it_is_said_only_once() -> Any:
    """Whoever is connected has heard it, so why say it again."""

    def to_say(undos: Any, news: Any, *, told: Any, now: int) -> frozenset[str]:
        return frozenset([*undos, *news]) - told.keys()

    return patch.object(reminders, "to_say", to_say)


def _somebody_who_is_away_is_waited_for() -> Any:
    """They will come back some day."""

    return patch.object(transaction, "LONGEST_WAIT_MS", FOR_EVER * 86_400_000)


def _it_is_said_again_until_it_works() -> Any:
    """That it did not work is no reason to stop."""

    real = records.still_asked
    return patch.object(
        records, "still_asked", lambda *steps, to, left: real(*steps, to=to, left=1)
    )


def _trying_again_is_the_same_undo() -> Any:
    """It asks for the same thing, so why should it have another name."""

    real = InterventionTransactionCoordinator._take_back

    def take_back(self: Any, draft: Any, reason: Any, because: str) -> None:
        if draft.stage is State.RESTORE_FAILED:
            self._move(draft, State.RESTORING, because)
        else:
            real(self, draft, reason, because)

    return patch.object(InterventionTransactionCoordinator, "_take_back", take_back)


def _the_last_process_may_still_answer() -> Any:
    """Its permission has no time left, but a report may be on its way."""

    def is_over(self: Any, item: Any) -> bool:
        if item.stage is not State.APPLYING:
            return bool(real(self, item))
        grant = records.permission(item)
        return grant is not None and records.good_for(grant, self._clock) <= -10_000

    real = InterventionTransactionCoordinator._is_over
    return patch.object(InterventionTransactionCoordinator, "_is_over", is_over)


def _whoever_withdraws_has_to_call() -> Any:
    """The surfaces ask for what is to be taken back, so nobody else need look."""

    real = transaction.settle
    return patch.object(
        transaction, "settle",
        lambda state, why: Act.LEAVE if why is Why.WITHDRAWN else real(state, why),
    )


def _any_withdrawal_is_for_everything() -> Any:
    """Better too much than too little."""

    def lost(item: Any, withdrawn: Any, *, over_for: int = 0) -> bool:
        grant = records.permission(item)
        return grant is not None and withdrawn.minimum > grant.consent_revision

    return patch.object(records, "lost_its_consent", lost)


def _a_withdrawal_counts_whenever_it_comes() -> Any:
    """Consent is gone, so the change has to go."""

    real = records.lost_its_consent
    return patch.object(records, "lost_its_consent", lambda item, gone, over_for=0: real(item, gone))


def _the_last_withdrawal_says_it_all() -> Any:
    """Why remember those before it."""

    real = ConsentLadder._withdraw

    def withdraw(self: Any, scope: str, name: str = "") -> None:
        self._withdrawn = {}
        real(self, scope, name)

    return patch.object(ConsentLadder, "_withdraw", withdraw)


def _an_error_is_no_reason_to_read_again() -> Any:
    """Nothing was written, so nothing has changed."""

    @asynccontextmanager
    async def alone(self: Any) -> AsyncIterator[Any]:
        async with self._lock:
            try:
                if self._memory is None:
                    self._memory = (await self._store.load()).transactions
                    self._ages.remember(self._memory.values(), from_disk=True)
                yield self._memory
            except Exception:
                self._memory = None
                raise

    return patch.object(InterventionTransactionCoordinator, "_alone", alone)


PLANTED: dict[str, tuple[Callable[[], Any], str]] = {
    "it is said only once": (_it_is_said_only_once, ENDS),
    "somebody who is away is waited for": (_somebody_who_is_away_is_waited_for, ENDS),
    "it is said again until it works": (_it_is_said_again_until_it_works, PATIENT),
    "trying again is the same undo": (_trying_again_is_the_same_undo, ENDS),
    "the last process may still answer": (_the_last_process_may_still_answer, ENDS),
    "whoever withdraws has to call": (_whoever_withdraws_has_to_call, VOID),
    "any withdrawal is for everything": (_any_withdrawal_is_for_everything, ACCEPTED),
    "a withdrawal counts whenever it comes": (_a_withdrawal_counts_whenever_it_comes, ACCEPTED),
    "the last withdrawal says it all": (_the_last_withdrawal_says_it_all, VOID),
    "only an error makes it read again": (_an_error_is_no_reason_to_read_again, MEMORY),
}


@pytest.mark.parametrize("mistake", PLANTED)
def test_a_desk_that_is_careless_is_found_out(mistake: str) -> None:
    plant, promise = PLANTED[mistake]
    with plant():
        findings = _look(ONE_CONNECTION, range(3_000), until={promise}, simplify=False)
    assert promise in findings.broken, f"{findings.runs} runs, and nobody noticed"


# -- two scenes ---------------------------------------------------------------


def _a_power_cut_after_it_is_kept(put_away: bool) -> tuple[str, list[int]]:
    """The surfaces were told, and have forgotten how to undo it. All they know is that it
    was left. Then the power fails, and the clock is an hour behind afterwards, so that by
    the clock there would still be time. The person presses Undo, if there is still a button."""

    story = Troubled(Tape(), Weather())
    story.world.calm = True
    _deliver_everything(story)
    assert story.state() == "applied"
    if put_away:
        drive(story.coordinator.put_away(story.intervention_id))
    for _ in range(8):
        story._advance(45_000)
        _deliver_everything(story)
    assert story.state() == "kept"
    known = [entry for surface in story.surfaces.values() for entry in surface.kept.entries]
    assert [(entry.phase, dict(entry.inverse)) for entry in known] == [(Phase.LEFT, {})] * 2
    story.clock.jump_wall(-3_600_000)
    story._power_cut()
    story._reconnect()
    story._ask_back()
    _deliver_everything(story)
    return story.state(), [len(surface.screen) for surface in story.surfaces.values()]


def _deliver_everything(story: Troubled) -> None:
    while arrivals := story.world.arrivals():
        story._deliver(arrivals[0])()


@pytest.mark.parametrize("put_away", [False, True], ids=["its time was over", "with the card"])
def test_what_somebody_was_told_is_still_true_after_a_power_cut(put_away: bool) -> None:
    assert _a_power_cut_after_it_is_kept(put_away) == ("kept", [1, 1])


@pytest.mark.parametrize("put_away", [False, True], ids=["its time was over", "with the card"])
def test_otherwise_the_desk_would_say_that_it_is_undone(put_away: bool) -> None:
    real = CrashingStore.commit

    async def commit(self: TroubledStore, changed: Any, forgotten: Any = (), *, firm: bool) -> None:
        told = any(item.state == "kept" for item in changed)
        await real(self, changed, forgotten, firm=firm and not told)

    with patch.object(TroubledStore, "commit", commit):
        assert _a_power_cut_after_it_is_kept(put_away) == ("restored", [1, 1])


def _a_browser_is_closed_for(days: int) -> tuple[str, int, list[Phase]]:
    """Somebody wants a page back while their browser is closed, and tries again whenever
    Cortex has given up. When the browser is there again it is asked for something new
    first, and that is when it lets go of what is old. Then the desk says what it has for it.

    Returns how the desk says it ended, how many pages are open, and what the browser
    remembers of the first one."""

    story = Troubled(Tape(), Weather())
    story.world.calm = True
    story._deliver_everything()
    story.never_back = CHROME
    story._cut(CHROME)
    story._ask_back()
    for _ in range(days):
        story._let_time_pass(DAY_MS, step=DAY_MS)
        if story.state() == "restore_failed":
            story._try_again()
    story.never_back = None
    first, story.intervention_id = story.intervention_id, "int_afterwards"
    story._propose()
    story._deliver_everything()
    story._reconnect()
    story._deliver_everything()
    story.intervention_id = first
    chrome = story.surfaces[CHROME]
    known = [entry.phase for entry in chrome.journal if entry.step.startswith(first)]
    return story.state(), len(chrome.screen), known


def test_a_browser_that_was_closed_for_four_weeks_still_knows_the_way_back() -> None:
    assert _a_browser_is_closed_for(27) == ("restored", 1, [])


def test_later_the_desk_asks_nobody_and_the_browser_has_let_go() -> None:
    assert _a_browser_is_closed_for(31) == ("forgotten", 2, [Phase.LEFT])


def test_if_it_let_go_any_earlier_the_desk_would_say_that_it_is_undone() -> None:
    with patch.object(wire, "LET_GO_AFTER_MS", 26 * DAY_MS):
        assert _a_browser_is_closed_for(27) == ("restored", 2, [Phase.LEFT])
