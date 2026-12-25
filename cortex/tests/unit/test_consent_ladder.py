"""What a person lets Cortex do on this Mac, and how they take it back."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.services.consent.ladder import EVERYTHING, ConsentLadder
from cortex.services.consent.policy import KINDS, ConsentPolicy
from cortex.storage import SQLiteDatabase
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.tests.unit.transaction_desk import Shelf

SEARCH, TAB, PAGE = "search_error", "highlight_tab", "open_url"
DAY_MS = 86_400_000


@pytest.fixture
def shelf() -> Shelf:
    return Shelf()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=5_000_000_000)


@pytest.fixture
def ladder(shelf: Shelf, clock: FakeClock) -> ConsentLadder:
    return ConsentLadder(store=shelf, clock=clock)


async def taken_back(ladder: ConsentLadder) -> dict[str, int]:
    """The revision of the last withdrawal of each scope."""

    return {one.scope: one.revision for one in (await ladder.withdrawals()).made}


def stored(shelf: Shelf) -> dict[str, int]:
    """The same as it is written down."""

    assert shelf.kept is not None
    return {scope: revision for scope, _, revision, _ in shelf.kept["withdrawn"]}


# -- what may be offered -------------------------------------------------------------


async def test_everything_may_be_offered_to_a_new_user() -> None:
    assert await ConsentLadder().kinds() == dict.fromkeys(KINDS, True)


async def test_a_kind_of_change_can_be_switched_off_and_on_again(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    given = await ladder.revision()
    await ladder.switch(PAGE, on=False)
    assert await ladder.kinds() == {**dict.fromkeys(KINDS, True), PAGE: False}
    withdrawn = await ladder.withdrawals()
    assert withdrawn.since(PAGE, given) and not withdrawn.since(SEARCH, given)
    # The next process knows it, and so does whoever writes suggestions there.
    policy = ConsentPolicy()
    after = ConsentLadder(policy=policy, store=shelf)
    assert (await after.kinds())[PAGE] is False
    assert not policy.allows(PAGE) and policy.allows(SEARCH)

    minimum = await ladder.minimum_consent_revision()
    await ladder.switch(PAGE, on=True)
    assert await ladder.kinds() == dict.fromkeys(KINDS, True)
    assert await ladder.minimum_consent_revision() == minimum, "that takes nothing away"


async def test_switching_off_what_is_off_changes_nothing(ladder: ConsentLadder, shelf: Shelf) -> None:
    await ladder.switch(PAGE, on=False)
    before = await ladder.revision(), shelf.writes
    await ladder.switch(PAGE, on=False)
    await ladder.switch(SEARCH, on=True)
    assert (await ladder.revision(), shelf.writes) == before


async def test_a_switch_that_could_not_be_stored_says_so_and_holds(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    await ladder.kinds()
    shelf.broken = True
    with pytest.raises(OSError):
        await ladder.switch(PAGE, on=False)
    assert (await ladder.kinds())[PAGE] is False
    # The disk still refuses, and the person hears it again.
    with pytest.raises(OSError):
        await ladder.switch(PAGE, on=False)


@pytest.mark.parametrize("then", ["the same press", "a question", "another press", "news"])
async def test_what_could_not_be_stored_is_stored_with_whatever_comes_next(
    ladder: ConsentLadder, shelf: Shelf, then: str
) -> None:
    """Nobody has to press again, and whoever does is not told that it is done already."""

    given = await ladder.revision()
    shelf.broken = True
    with pytest.raises(OSError):
        await ladder.switch(PAGE, on=False)
    shelf.broken = False
    if then == "the same press":
        await ladder.switch(PAGE, on=False)
    elif then == "a question":
        await ladder.withdrawals()
    elif then == "another press":
        await ladder.switch(SEARCH, on=True)
    else:
        await ladder.apply_remote_revocation(TAB, "a")
    after = ConsentLadder(store=shelf)
    assert (await after.kinds())[PAGE] is False
    assert (await after.withdrawals()).since(PAGE, given)
    writes = shelf.writes
    await ladder.kinds()
    assert shelf.writes == writes, "once is enough"


async def test_what_there_is_not_cannot_be_switched(ladder: ConsentLadder, shelf: Shelf) -> None:
    for on in (True, False):
        with pytest.raises(ValueError, match="no such kind"):
            await ladder.switch("close_tab", on=on)
    assert (shelf.writes, await ladder.revision()) == (0, 0)


def test_what_nobody_can_do_is_never_allowed() -> None:
    assert not ConsentPolicy().allows("paint_the_fence")


async def test_nothing_changes_while_a_permission_is_being_written_down(ladder: ConsentLadder) -> None:
    async with ladder.held() as (policy, revision):
        assert policy.allows(PAGE)
        withdrawal = asyncio.create_task(ladder.withdraw())
        await asyncio.sleep(0.01)
        assert not withdrawal.done()
    await asyncio.wait_for(withdrawal, 1)
    assert await ladder.revision() > revision


# -- taking consent back ----------------------------------------------------------------


async def test_a_withdrawal_voids_what_was_permitted_before_it(ladder: ConsentLadder) -> None:
    given = await ladder.revision()
    await ladder.withdraw(SEARCH)
    withdrawn = await ladder.withdrawals()
    assert withdrawn.since(SEARCH, given) and not withdrawn.since(TAB, given)
    assert await ladder.minimum_consent_revision() == given + 1 == await ladder.revision()
    # What is permitted from now on is good, and it may still be offered.
    assert not withdrawn.since(SEARCH, given + 1)
    assert (await ladder.kinds())[SEARCH]


async def test_everything_can_be_withdrawn_at_once(ladder: ConsentLadder) -> None:
    await ladder.withdraw(SEARCH)
    given = await ladder.revision()
    await ladder.withdraw()
    withdrawn = await ladder.withdrawals()
    assert withdrawn.since(SEARCH, given) and withdrawn.since("never_heard_of", given)


async def test_a_withdrawal_that_cannot_be_stored_holds_and_says_so(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    given = await ladder.revision()
    shelf.broken = True
    for _ in range(2):
        with pytest.raises(OSError):
            await ladder.withdraw()
    assert (await ladder.withdrawals()).since(SEARCH, given)
    shelf.broken = False
    await ladder.withdraw()
    assert stored(shelf) == {EVERYTHING: given + 3}
    assert (await ConsentLadder(store=shelf).withdrawals()).since(SEARCH, given + 2)


async def test_how_long_ago_it_was_is_known_whatever_the_clock_says(
    ladder: ConsentLadder, shelf: Shelf, clock: FakeClock
) -> None:
    """Whoever asks wants to know whether a change could still be undone at that moment."""

    async def ago(whom: ConsentLadder, at_least: int) -> bool:
        return (await whom.withdrawals()).since(SEARCH, 0, ago=at_least)

    await ladder.withdraw(SEARCH)
    clock.sleep(1_000)
    clock.jump_wall(-3 * DAY_MS)
    assert (await ago(ladder, 1_000), await ago(ladder, 1_001)) == (True, False)
    # Whatever is stored after that has the date that belongs to it now.
    await ladder.switch(TAB, on=False)
    clock.reboot(monotonic_ns=7)
    after = ConsentLadder(store=shelf, clock=clock)
    assert (await ago(after, 1_000), await ago(after, 1_001)) == (True, False)
    # A date that is still to come says nothing, so in doubt it was in time.
    clock.jump_wall(-DAY_MS)
    clock.reboot()
    assert await ago(ConsentLadder(store=shelf, clock=clock), DAY_MS - 1_000)


async def test_every_withdrawal_is_known_and_not_only_the_last(
    ladder: ConsentLadder, clock: FakeClock
) -> None:
    """The first one may have come in time, and the second one not any more."""

    await ladder.withdraw(SEARCH)
    clock.sleep(1_000)
    await ladder.withdraw()
    assert (await ladder.withdrawals()).since(SEARCH, 0, ago=1_000)
    assert not (await ladder.withdrawals()).since(TAB, 0, ago=1_000)


async def test_an_old_withdrawal_is_forgotten_but_never_a_name(
    ladder: ConsentLadder, shelf: Shelf, clock: FakeClock
) -> None:
    """After a month no participant can take anything back any more. The news from another
    Mac may be brought again at any time."""

    await ladder.withdraw(SEARCH)
    await ladder.apply_remote_revocation(TAB, "a")
    clock.sleep(31 * DAY_MS)
    await ladder.withdraw(PAGE)
    assert stored(shelf) == await taken_back(ladder) == {TAB: 2, PAGE: 3}
    assert await ladder.apply_remote_revocation(TAB, "a") is False


# -- withdrawn on another Mac -------------------------------------------------------------


async def test_a_withdrawal_from_another_mac_counts_once(ladder: ConsentLadder) -> None:
    given = await ladder.revision()
    assert await ladder.apply_remote_revocation(SEARCH, "a") is True
    assert (await ladder.withdrawals()).since(SEARCH, given)
    revision = await ladder.revision()
    assert await ladder.apply_remote_revocation(SEARCH, "a") is False
    assert await ladder.minimum_consent_revision() == revision == await ladder.revision()


async def test_every_withdrawal_counts_whatever_the_clocks_say(ladder: ConsentLadder) -> None:
    """The second Mac's clock is slow, so its news looks older than it is."""

    await ladder.apply_remote_revocation(SEARCH, "from a Mac with the right time")
    given = await ladder.revision()
    assert await ladder.apply_remote_revocation(SEARCH, "from one that is slow") is True
    assert (await ladder.withdrawals()).since(SEARCH, given)


async def test_one_name_may_stand_for_several_kinds(ladder: ConsentLadder) -> None:
    assert await ladder.apply_remote_revocation(SEARCH, "a") is True
    assert await ladder.apply_remote_revocation(TAB, "a") is True
    assert await taken_back(ladder) == {SEARCH: 1, TAB: 2}


async def test_a_newer_mac_may_withdraw_what_this_one_cannot_do(ladder: ConsentLadder) -> None:
    given = await ladder.revision()
    assert await ladder.apply_remote_revocation("paint_the_fence", "a") is True
    assert not (await ladder.withdrawals()).since(SEARCH, given)


async def test_the_news_is_remembered_by_the_next_process(ladder: ConsentLadder, shelf: Shelf) -> None:
    await ladder.apply_remote_revocation(SEARCH, "a")
    after = ConsentLadder(store=shelf)
    assert await after.apply_remote_revocation(SEARCH, "a") is False
    assert await after.minimum_consent_revision() == 1 == await after.revision()


async def test_news_that_could_not_be_stored_holds_and_can_be_brought_again(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    given = await ladder.revision()
    shelf.broken = True
    for _ in range(2):
        with pytest.raises(OSError):
            await ladder.apply_remote_revocation(SEARCH, "a")
    assert (await ladder.withdrawals()).since(SEARCH, given)
    shelf.broken = False
    assert await ladder.apply_remote_revocation(SEARCH, "a") is False, "it counts since the first time"
    assert await ladder.revision() == given + 1
    assert await ConsentLadder(store=shelf).apply_remote_revocation(SEARCH, "a") is False


# -- what is stored ----------------------------------------------------------------------


async def test_what_cannot_be_read_is_not_taken_for_a_new_user(shelf: Shelf) -> None:
    first = ConsentLadder(store=shelf)
    await first.switch(SEARCH, on=False)
    kept = copy.deepcopy(shelf.kept)
    second = ConsentLadder(store=shelf)
    shelf.broken = True
    questions: list[Callable[[], Awaitable[Any]]] = [
        second.kinds, second.revision, second.withdrawals, second.withdraw,
        lambda: second.switch(PAGE, on=False),
        lambda: second.apply_remote_revocation(TAB, "a"),
        second.held().__aenter__,
    ]
    for ask in questions:
        with pytest.raises(OSError):
            await ask()
    shelf.broken = False
    assert shelf.kept == kept
    assert (await second.kinds())[SEARCH] is False
    assert await second.minimum_consent_revision() == 1


async def test_nothing_is_lost_while_it_is_being_read() -> None:
    reading, go_on = asyncio.Event(), asyncio.Event()

    class Slow(Shelf):
        async def get_json(self, key: str) -> dict[str, Any] | None:
            reading.set()
            await go_on.wait()
            return await super().get_json(key)

    ladder = ConsentLadder(store=Slow({"switched_off": [], "revision": 7}))
    question = asyncio.create_task(ladder.revision())
    await reading.wait()
    withdrawal = asyncio.create_task(ladder.withdraw(SEARCH))
    await asyncio.sleep(0)
    go_on.set()
    await asyncio.gather(question, withdrawal)
    assert await taken_back(ladder) == {SEARCH: 8}


async def test_an_erase_that_fails_finds_everything_stored_and_loses_nothing(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    await ladder.withdraw(SEARCH)
    shelf.broken = True
    with pytest.raises(OSError):
        await ladder.switch(TAB, on=False)
    with pytest.raises(OSError):
        async with ladder.forget():
            pytest.fail("what is not stored yet would be lost without a word")
    shelf.broken = False
    await ladder.go_on_from(7)
    with pytest.raises(OSError):
        async with ladder.forget():
            raise OSError("the disk is full")
    assert (await ladder.kinds())[TAB] is False
    assert await taken_back(ladder) == {SEARCH: 1, TAB: 2}
    assert await ladder.revision() == 7, "a permission is known that was given under this one"


async def test_what_this_process_has_seen_it_knows_better_than_the_disk(
    ladder: ConsentLadder, clock: FakeClock
) -> None:
    """The disk is read again after an erase that failed, and the clock was set meanwhile."""

    await ladder.withdraw(SEARCH)
    clock.jump_wall(-DAY_MS)
    with pytest.raises(OSError):
        async with ladder.forget():
            raise OSError("the disk is full")
    assert not (await ladder.withdrawals()).since(SEARCH, 0, ago=1), "it was just now"


@pytest.mark.parametrize("lost", ["erased", "damaged"])
async def test_numbers_that_were_lost_go_on_from_the_last_permission(
    shelf: Shelf, clock: FakeClock, lost: str
) -> None:
    """Somebody has agreed under revision 5. If the numbers began again at 0, the next four
    withdrawals would seem to be older than that."""

    if lost == "damaged":
        shelf.kept = {"switched_off": 7}
    ladder = ConsentLadder(store=shelf, clock=clock)
    await ladder.go_on_from(5)
    await ladder.withdraw(PAGE)
    assert (await ladder.withdrawals()).since(PAGE, 5)
    assert await ladder.revision() == 6
    await ladder.go_on_from(5)
    assert await ladder.revision() == 6


LEARNED = {SEARCH: {"level": 3, "approvals": 1, "approval_timestamps": [1.0]}}


@pytest.mark.parametrize(
    ("stored", "off"),
    [
        ({"action_states": LEARNED, "global_max": 3}, set()),
        ({"action_states": LEARNED, "global_max": 2}, {PAGE, "resume_last_active_file", "open_workspace_file"}),
        (
            {
                "action_states": LEARNED, "global_max": 3, "revision": 41,
                "policy": {"levels": {TAB: 1, PAGE: 4, "close_tab": 2}, "global_max": 3},
            },
            {PAGE},
        ),
    ],
    ids=["before the database", "with a limit", "0.6.0"],
)
async def test_an_update_allows_nothing_that_was_not_allowed_before(
    stored: dict[str, Any], off: set[str], clock: FakeClock
) -> None:
    shelf = Shelf(stored)
    ladder = ConsentLadder(store=shelf, clock=clock)
    assert {kind for kind, allowed in (await ladder.kinds()).items() if not allowed} == off
    revision = stored.get("revision", 0)
    assert await ladder.revision() == revision
    await ladder.withdraw(TAB)
    assert shelf.kept == {
        "switched_off": sorted(off), "revision": revision + 1,
        "withdrawn": [[TAB, "", revision + 1, clock.unix_ms()]],
    }, "what was learned is not carried on"


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[SQLiteDatabase]:
    found = SQLiteDatabase(tmp_path / "data" / "cortex.sqlite3")
    yield found
    await found.close()


async def test_it_lives_in_the_database(database: SQLiteDatabase) -> None:
    ladder = ConsentLadder(store=SQLiteKeyValueStore(database))
    await ladder.switch(SEARCH, on=False)
    await ladder.apply_remote_revocation(TAB, "a")
    after = ConsentLadder(store=SQLiteKeyValueStore(database))
    assert await after.kinds() == await ladder.kinds()
    assert await taken_back(after) == {SEARCH: 1, TAB: 2}
    assert await after.apply_remote_revocation(TAB, "a") is False


# -- erasing ---------------------------------------------------------------------------------


async def test_if_what_is_stored_is_damaged_nothing_is_offered_until_somebody_says_so(
    database: SQLiteDatabase,
) -> None:
    store = SQLiteKeyValueStore(database)
    await ConsentLadder(store=store).switch(SEARCH, on=False)
    await database.transaction(lambda c: c.execute("UPDATE key_values SET value_json='{}'"))
    ladder = ConsentLadder(store=store)
    assert await ladder.kinds() == dict.fromkeys(KINDS, False)
    assert await taken_back(ladder) == {}, "nobody knows of any"
    await ladder.switch(PAGE, on=True)
    assert await ConsentLadder(store=store).kinds() == dict.fromkeys(KINDS, False) | {PAGE: True}


@pytest.mark.parametrize(
    "odd",
    [
        {"switched_off": 7}, {"switched_off": [["open_url"]]}, {"policy": []},
        {"policy": {"levels": {PAGE: None}}}, {"switched_off": [], "withdrawn": {PAGE: 2}},
        {"switched_off": [], "withdrawn": [[PAGE, "", "2", 5]]}, {"switched_off": [], "revision": "x"},
    ],
    ids=str,
)
async def test_what_no_version_has_written_counts_as_damaged(odd: dict[str, Any]) -> None:
    """A later version may have, before somebody went back to this one."""

    ladder = ConsentLadder(store=Shelf(odd))
    assert await ladder.kinds() == dict.fromkeys(KINDS, False)
    await ladder.withdraw()
    assert (await ladder.withdrawals()).since(PAGE, 0)


async def test_after_erasing_a_new_user_begins(shelf: Shelf) -> None:
    policy = ConsentPolicy()
    ladder = ConsentLadder(policy=policy, store=shelf)
    await ladder.switch(SEARCH, on=False)
    await ladder.apply_remote_revocation(TAB, "a")
    async with ladder.forget():
        shelf.kept = None
    assert await ladder.kinds() == dict.fromkeys(KINDS, True)
    assert policy.allows(SEARCH)
    assert shelf.kept is None
    # Whoever writes next writes only what is new.
    await ladder.withdraw(PAGE)
    assert shelf.kept is not None and shelf.kept["switched_off"] == []
    assert stored(shelf) == {PAGE: 3}


@pytest.mark.parametrize("error", [OSError("the disk is full"), asyncio.CancelledError()])
async def test_what_was_erased_does_not_come_back_although_the_end_of_it_failed(
    ladder: ConsentLadder, shelf: Shelf, error: BaseException
) -> None:
    """Only the disk knows whether it was erased before the error."""

    await ladder.switch(SEARCH, on=False)
    await ladder.apply_remote_revocation(PAGE, "a")
    with pytest.raises(type(error)):
        async with ladder.forget():
            shelf.kept = None
            raise error
    assert await ladder.kinds() == dict.fromkeys(KINDS, True)
    await ladder.switch(TAB, on=False)
    assert shelf.kept is not None and shelf.kept["switched_off"] == [TAB]
    assert stored(shelf) == {TAB: 3}


async def test_forgotten_consent_is_not_withdrawn_consent(ladder: ConsentLadder) -> None:
    given = await ladder.revision()
    async with ladder.forget():
        pass
    assert not (await ladder.withdrawals()).since(PAGE, given)
    assert await ladder.revision() == given, "participants compare it with the last one they heard"


async def test_what_was_withdrawn_a_moment_ago_still_has_to_go(
    ladder: ConsentLadder, shelf: Shelf
) -> None:
    """Whoever erases everything right after that has not given their consent again."""

    given = await ladder.revision()
    await ladder.apply_remote_revocation(PAGE, "a")
    async with ladder.forget():
        shelf.kept = None
    assert (await ladder.withdrawals()).since(PAGE, given)
    assert await ladder.apply_remote_revocation(PAGE, "a") is False
    assert shelf.kept is None


async def test_nobody_writes_while_it_is_being_erased(ladder: ConsentLadder, shelf: Shelf) -> None:
    await ladder.withdraw(SEARCH)
    async with ladder.forget():
        late = asyncio.create_task(ladder.withdraw(TAB))
        await asyncio.sleep(0.01)
        shelf.kept = None
        assert not late.done()
    await asyncio.wait_for(late, 1)
    assert set(stored(shelf)) == {TAB}
