"""What the estimate is told of somebody, as macOS, their browser and their editor say it."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.context import FileInFront, InFront, TabInfo
from cortex.services.context_engine import Programs
from cortex.services.estimate import FailedAttempts, SameError
from cortex.services.following import Following, Places
from cortex.services.keeping.presence import Presence
from cortex.services.noticing import Going, HardGoing, Look
from cortex.services.suggesting.moment import Moment
from cortex.storage.database import SQLiteDatabase
from cortex.storage.estimate_store import EstimateStore
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.storage.maintenance import StorageMaintenance
from cortex.tests.support.clients import FakeClient, FakeClients, browser, editor
from cortex.tests.support.played import CHROME, CODE, TERMINAL, PlayedMac

MINUTE = 60.0
SAFARI, SPOTLIGHT, CORTEX = "com.apple.Safari", "com.apple.Spotlight", "com.cortex.daemon"
MAIL = "com.apple.mail"


def page(site: str, title: str = "A page", kind: str = "documentation", name: str = "") -> InFront:
    tab = TabInfo(tab_id=1, title=title, url=site, tab_type=kind, page=name or title)  # type: ignore[arg-type]
    return InFront(tab=tab)


def file(repository: str = "github.com/a/parser", path: str = "parser.py") -> InFront:
    return InFront(file=FileInFront(repository=repository, path=path))


class Somebody:
    """At a Mac, with an editor and a browser that say what is in front in them."""

    def __init__(self, database: SQLiteDatabase, clock: FakeClock) -> None:
        self.clock, self.mac = clock, PlayedMac(clock)
        self.wanted, self.paused = True, False
        self.browser, self.editor = browser(), editor()
        self.clients = FakeClients(self.browser, self.editor)
        self.presence = Presence(clock, self.mac)
        self.programs = Programs(self.clients, self.mac.in_front, clock)
        self.moment = Moment()
        self.following = Following(
            clock, rows=EstimateStore(database), store=SQLiteKeyValueStore(database, clock=clock),
            moment=self.moment, places=Places(clock, lambda tab: None),
            words=self.programs, in_front=self.mac.in_front,
            calling=self.mac.microphone_in_use, wanted=lambda: self.wanted,
            paused=lambda: self.paused,
        )  # fmt: skip

    async def begins(self) -> Somebody:
        await self.following.load()
        return self

    def says(self, client: FakeClient, front: InFront) -> None:
        self.programs.hear(client, front)
        self.following.front()

    def turns_to(self, program: str, front: InFront | None = None) -> None:
        """It comes to the front, and says by itself what is in it, if it does."""

        for client in (self.browser, self.editor):
            if self.programs.word(self.mac.front) is not None:
                self.programs.hear(client, InFront())
        self.mac.front = program
        if front is not None:
            self.says(self.editor if program == CODE else self.browser, front)

    def works(self, minutes: float, *, hard: Sequence[HardGoing] = ()) -> None:
        """At the keys all the while, seen every ten seconds."""

        for _ in range(round(minutes * 6)):
            self.mac.wait(10)
            self.mac.is_typed_on()
            self.looks(hard)

    def rests(self, minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            self.mac.wait(10)
            self.looks()

    def looks(self, hard: Sequence[HardGoing] = ()) -> None:
        self.following.look(self.presence.idle())
        self.following.saw(Look(at=self.at, working=True, present=True), hard)

    @property
    def at(self) -> float:
        return self.clock.continuous_ns() / 1e9

    @property
    def finished(self) -> bool:
        """This would be the moment for something that has nothing to do with the task."""

        return self.moment.good(self.at, "the rest", waits_since=self.at, hands=60.0) is not None


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[SQLiteDatabase]:
    database = SQLiteDatabase(tmp_path / "cortex.sqlite3")
    await database.start()
    yield database
    await database.close()


@pytest.fixture
async def somebody(database: SQLiteDatabase) -> AsyncIterator[Somebody]:
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**15)
    somebody = await Somebody(database, clock).begins()
    yield somebody
    await somebody.following.close()


# -- what is in front -------------------------------------------------------


async def test_a_repository_with_its_terminal_and_its_pages_is_one_thing(
    somebody: Somebody,
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(4)
    somebody.turns_to(TERMINAL)
    somebody.works(2)
    somebody.turns_to(CHROME, page("https://docs.python.org"))
    somebody.works(2)
    somebody.turns_to(CODE, file(path="lexer.py"))
    somebody.works(4)
    now = somebody.following.estimate.now()
    assert (now.undivided, now.deep) == (1.0, True)
    assert somebody.following.going() == Going(deep=True)
    assert now.piece is not None and now.piece.seconds >= 11 * 60


async def test_of_a_page_the_site_counts_and_not_its_title(somebody: Somebody) -> None:
    for number in range(12):
        somebody.turns_to(CHROME, page("https://news.example", f"({number}) new messages"))
        somebody.works(1)
    assert somebody.following.estimate.now().undivided == 1.0


async def test_two_repositories_in_turn_are_two_things(somebody: Somebody) -> None:
    for _ in range(6):
        for name in ("a/parser", "a/shop"):
            somebody.turns_to(CODE, file(f"github.com/{name}"))
            somebody.works(1.5)
    now = somebody.following.estimate.now()
    assert now.undivided is not None and now.undivided < 0.5
    assert not now.deep


async def test_files_without_a_repository_belong_to_their_window(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file("", "notes.md"))
    somebody.works(6)
    somebody.turns_to(CODE, file("", "more notes.md"))
    somebody.works(6)
    assert somebody.following.going().deep


async def test_whoever_passes_by_spotlight_or_cortex_is_still_with_the_last(
    somebody: Somebody,
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(6)
    for program in (SPOTLIGHT, CORTEX):
        somebody.turns_to(program)
        somebody.works(3)
    assert somebody.following.going().deep


# -- and what nobody says ---------------------------------------------------


async def test_a_browser_has_two_seconds_to_say_what_it_shows(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    somebody.turns_to(CHROME)
    somebody.looks()
    somebody.mac.wait(1.9)
    somebody.mac.is_typed_on()
    somebody.looks()
    assert somebody.following.estimate.now().deep, "its word may be on its way"
    somebody.mac.wait(0.2)
    somebody.looks()
    somebody.works(2)
    assert not somebody.following.estimate.now().deep
    somebody.works(4)
    assert somebody.following.estimate.now().unknown == "not told"
    somebody.says(somebody.browser, page("https://docs.python.org"))
    somebody.works(4)
    assert somebody.following.estimate.now().undivided == 1.0


@pytest.mark.parametrize("program", [SAFARI, CHROME, CODE])
async def test_nobody_waits_for_a_program_that_is_not_connected(
    somebody: Somebody, program: str
) -> None:
    somebody.clients.there.clear()
    somebody.turns_to(program)
    somebody.works(6)
    now = somebody.following.estimate.now()
    assert (now.undivided, now.unknown) == (None, "not told")


async def test_a_new_tab_says_nothing_about_itself(somebody: Somebody) -> None:
    somebody.turns_to(CHROME, page("", "New tab"))
    somebody.works(6)
    assert somebody.following.estimate.now().unknown == "not told"


# -- whether anybody is there -----------------------------------------------


async def test_whoever_locks_the_screen_is_not_there_until_they_are_back(
    somebody: Somebody,
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    somebody.mac.locked = True
    somebody.rests(1)
    assert somebody.following.estimate.now().unknown == "nobody there"
    somebody.mac.locked = False
    somebody.works(4)
    assert somebody.following.estimate.now().undivided == 1.0


async def test_on_a_call_nobody_can_tell_whatever_is_touched(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    somebody.mac.on_a_call = True
    somebody.works(4)
    now = somebody.following.estimate.now()
    assert (now.undivided, now.unknown, now.deep) == (None, "on a call", False)
    somebody.mac.on_a_call = False
    somebody.works(4)
    assert somebody.following.estimate.now().undivided == 1.0


# -- a pause, and the switch ------------------------------------------------


@pytest.mark.parametrize("how", ["paused", "switched off"])
async def test_nothing_is_told_meanwhile_and_afterwards_the_front_is_told_anew(
    somebody: Somebody, how: str
) -> None:
    def stops(stopped: bool) -> None:
        somebody.paused = stopped and how == "paused"
        somebody.wanted = not (stopped and how == "switched off")
        somebody.following.changed()

    somebody.turns_to(CODE, file())
    somebody.works(12)
    stops(True)
    assert (somebody.following.on, somebody.following.going()) == (False, Going())
    stopped = somebody.clock.unix_ms()
    somebody.works(8, hard=[HardGoing("parser.py E1", somebody.at, minutes=20)])
    told = somebody.following.estimate.day(0, somebody.clock.unix_ms())
    assert max(five.start_ms for five in told.fives) < stopped
    assert told.hard == ()
    stops(False)
    somebody.works(4)
    now = somebody.following.estimate.now()
    assert (now.undivided, now.why, now.deep) == (1.0, None, False)


async def test_a_call_that_goes_on_after_a_pause_is_still_one(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.mac.on_a_call = True
    somebody.works(1)
    somebody.paused = True
    somebody.following.changed()
    somebody.paused = False
    somebody.following.changed()
    somebody.works(4)
    assert somebody.following.estimate.now().unknown == "on a call"


# -- what is hard going -----------------------------------------------------


async def test_what_is_getting_nowhere_is_told_as_a_fact(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(10)
    began = somebody.at
    for minutes in range(8, 28):
        somebody.works(1, hard=[HardGoing("parser.py E1", began, minutes=minutes)])
    assert somebody.following.estimate.now().why == SameError(27)
    somebody.works(4, hard=[HardGoing("two-sum", somebody.at, failed=2)])
    assert somebody.following.estimate.now().why == FailedAttempts(2)
    assert not somebody.following.going().hard, "a rule looks at that fact itself"
    somebody.works(10)
    told = somebody.following.estimate.day(0, somebody.clock.unix_ms())
    assert [hard.fact for hard in told.hard] == [SameError(27)]


async def test_their_own_word_counts_for_the_rules_for_two_hours(somebody: Somebody) -> None:
    now = somebody.clock.unix_ms()
    somebody.following.estimate.said("hard", now - 60_000, now)
    assert somebody.following.going().hard
    somebody.rests(119)
    assert somebody.following.going().hard
    somebody.rests(1)
    assert not somebody.following.going().hard


# -- the moment -------------------------------------------------------------


@pytest.mark.parametrize("wanted", [True, False])
async def test_the_moment_hears_of_what_is_finished_with_or_without_the_estimate(
    somebody: Somebody, wanted: bool
) -> None:
    somebody.wanted = wanted
    somebody.turns_to(CHROME, page("https://a.org", "One"))
    somebody.works(1)
    assert not somebody.finished
    somebody.says(somebody.browser, page("https://a.org", "Another"))
    assert somebody.finished, "they have left the page"
    somebody.mac.wait(11)
    assert not somebody.finished

    somebody.mac.on_a_call = True
    somebody.works(3)
    assert not somebody.finished
    somebody.mac.on_a_call = False
    somebody.looks()
    assert somebody.finished, "the call has ended"
    somebody.mac.wait(11)

    somebody.rests(4)
    somebody.works(0.2)
    assert not somebody.finished, "that was no break"
    somebody.rests(6)
    somebody.works(0.2)
    assert somebody.finished, "they are back"


async def test_files_of_the_same_repository_are_the_same_thing_for_the_moment(
    somebody: Somebody,
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(5)
    somebody.says(somebody.editor, file(path="lexer.py"))
    assert not somebody.finished
    somebody.turns_to(MAIL)
    somebody.looks()
    assert somebody.finished


async def test_in_a_pause_nothing_is_a_moment(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(5)
    somebody.paused = True
    somebody.turns_to(MAIL)
    somebody.looks()
    assert not somebody.finished


# -- what is kept -----------------------------------------------------------


async def test_no_name_is_in_the_file_and_nobody_can_guess_one(
    somebody: Somebody, database: SQLiteDatabase, tmp_path: Path
) -> None:
    somebody.turns_to(CODE, file("github.com/somebody/secretproject"))
    somebody.works(20)
    somebody.turns_to(CHROME, page("https://www.secretsite.example", "Secret page"))
    somebody.works(20)
    await somebody.following.close()
    names = "secretproject", "secretsite", "Secret page"
    written = b"".join(path.read_bytes() for path in tmp_path.glob("cortex.sqlite3*"))
    assert not [name for name in names if name.encode() in written]
    digests = await database.read(
        lambda c: {row[0] for row in c.execute("SELECT thing_digest FROM estimate_pieces")}
    )  # fmt: skip
    assert somebody.following.digest("github.com/somebody/secretproject") in digests


async def test_a_piece_goes_on_after_a_restart(
    somebody: Somebody, database: SQLiteDatabase
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    await somebody.following.close()
    again = await Somebody(database, somebody.clock).begins()
    again.turns_to(CODE, file())
    again.works(1)
    assert again.following.going().deep
    await again.following.close()


async def test_once_everything_is_erased_everything_has_another_name(
    somebody: Somebody, database: SQLiteDatabase, tmp_path: Path
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(20)
    before = somebody.following.digest("github.com/a/parser")
    maintenance = StorageMaintenance(database, storage_root=tmp_path, clock=somebody.clock)
    maintenance.when_erased("derived", somebody.following.erased)
    await maintenance.erase(("derived",))
    told = somebody.following.estimate.day(0, somebody.clock.unix_ms() + 1)
    assert (told.fives, told.pieces) == ((), ())
    assert somebody.following.digest("github.com/a/parser") != before
    somebody.works(12)
    assert somebody.following.going().deep, "it goes on with what is in front"
    await somebody.following.close()
    again = await Somebody(database, somebody.clock).begins()
    assert again.following.digest("x") == somebody.following.digest("x"), "the key was kept"
