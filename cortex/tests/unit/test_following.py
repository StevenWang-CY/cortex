"""What the estimate is told of somebody, as macOS, their browser and their editor say it."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.ports.mac import Opens
from cortex.libs.schemas.context import FileInFront, InFront, TabInfo
from cortex.libs.schemas.views import SaidAct
from cortex.services.context_engine import Programs
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.estimate import FailedAttempts, SameError
from cortex.services.following import Following, Names, Places, Silent
from cortex.services.keeping.presence import Presence
from cortex.services.noticing import Going, HardGoing, Look
from cortex.services.presentation.facts import Stay, Stretch
from cortex.services.presentation.focus import FocusFacts
from cortex.services.presentation.line import without
from cortex.services.presentation.words import HOUR_MS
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
        self.wanted, self.paused, self.goal = True, False, ""
        self.browser, self.editor = browser(), editor()
        self.clients = FakeClients(self.browser, self.editor)
        self.presence = Presence(clock, self.mac)
        known = KnownPrograms(self.mac.about)
        self.programs = Programs(self.clients, self.mac.in_front, clock, known)
        self.names = Names(SQLiteKeyValueStore(database, clock=clock))
        self.places = Places(clock, lambda tab: None)
        self.silent = Silent(
            clock, known, here="here", stays=lambda: [Stay("here", 0, clock.unix_ms())],
            began=lambda: 0, could_say=self.programs.could_say,
        )  # fmt: skip
        self.following = Following(
            clock, rows=EstimateStore(database), names=self.names, places=self.places,
            known=known, words=self.programs, silent=self.silent, in_front=self.mac.in_front,
            goal=lambda: self.goal, calling=lambda: self.mac.on_a_call, wanted=lambda: self.wanted,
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


# -- what the camera sees ----------------------------------------------------


async def test_whoever_looks_at_their_phone_is_not_with_what_is_in_front(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    assert somebody.following.estimate.now().deep
    somebody.following.looks_away(True)
    for _ in range(9):
        somebody.mac.wait(10)
        somebody.following.seen()
        # That the editor says something meanwhile is no sign that anybody looks at it.
        somebody.says(somebody.editor, file(path="lexer.py"))
        somebody.looks()
    now = somebody.following.estimate.now()
    assert now.undivided is not None and now.undivided < 0.5 and now.piece is None
    somebody.following.looks_away(False)
    somebody.works(1.5)
    piece = somebody.following.estimate.now().piece
    assert piece is not None and piece.seconds == 90


async def test_what_came_to_the_front_meanwhile_is_what_they_are_with_afterwards(
    somebody: Somebody,
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(3)
    somebody.following.looks_away(True)
    somebody.turns_to(MAIL)
    somebody.rests(0.5)
    assert somebody.following.aside
    somebody.following.looks_away(False)
    somebody.works(4)
    # Four minutes of mail, and half a minute each for the file and for whatever it was.
    assert somebody.following.estimate.now().undivided == pytest.approx(0.39, abs=0.01)
    somebody.works(1)
    assert somebody.following.estimate.now().undivided == 1.0


async def test_after_a_pause_nobody_remembers_that_they_looked_away(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(3)
    somebody.following.looks_away(True)
    somebody.paused = True
    somebody.following.changed()
    somebody.mac.wait(60)
    somebody.paused = False
    somebody.following.changed()
    somebody.works(4)
    assert somebody.following.estimate.now().undivided == 1.0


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


@pytest.mark.parametrize(("name", "opens"), [("Comet", "pages"), ("Xcode", "code")])
async def test_a_browser_or_an_editor_that_nobody_knows_is_not_one_thing(
    somebody: Somebody, name: str, opens: Opens
) -> None:
    """Whoever is in it all day may be with one thing or with fifty."""

    somebody.mac.others[name] = (name, opens)
    somebody.turns_to(name)
    somebody.works(4)
    assert somebody.following.stands().unknown == "not told", "nobody has asked macOS yet"
    await somebody.programs.learn()
    somebody.works(20)
    stands = somebody.following.stands()
    assert (stands.unknown, stands.front, stands.since) == ("not told", name, None)
    assert somebody.silent.not_connected() == [], "nobody has tried to connect it"
    if name == "Comet":
        somebody.turns_to(name, page("https://docs.python.org"))
        somebody.works(20)
        assert somebody.following.piece is not None, "it has the extension after all"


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


# -- what is no work -------------------------------------------------------

FILM = page("https://www.youtube.com", "Slow Horses: the ten best scenes", "video")


async def test_a_film_is_no_piece_of_the_day_and_makes_the_line_no_heavier(
    somebody: Somebody,
) -> None:
    """An hour of work, and then two of a film with the goal of the morning."""

    began = somebody.clock.unix_ms()
    somebody.goal = "Write the parser"
    somebody.turns_to(CODE, file())
    somebody.works(60)
    turned = somebody.clock.unix_ms()
    assert somebody.following.piece is not None
    somebody.turns_to(CHROME, FILM)
    somebody.works(120)
    now = somebody.clock.unix_ms()
    assert somebody.following.aside
    assert (somebody.following.piece, somebody.following.going()) == (None, Going())

    told = somebody.following.of(began, now)
    [piece] = told.pieces
    assert piece.end <= turned and [piece] == [
        Stretch(one.start_ms, one.end_ms) for one in somebody.following.pieces(began, now)
    ]
    assert max(reading.at for reading in told.readings) <= turned + 5 * 60_000
    film = sum(part.end - part.start for part in told.asides)
    assert abs(film - (now - turned)) <= 5 * 60_000
    assert max(part.end for part in told.asides) == now, "also what the last five minutes were"

    somebody.turns_to(CODE, file())
    somebody.works(0.5)
    assert not somebody.following.aside and somebody.following.piece is None, "a look is no return"
    somebody.works(2)
    assert somebody.following.piece is not None and somebody.following.piece.start_ms >= now


async def test_whoever_watches_a_film_hardly_touches_anything(somebody: Somebody) -> None:
    """Whenever they do, it is known that it was the film."""

    somebody.turns_to(CODE, file())
    somebody.works(10)
    came = somebody.clock.unix_ms()
    somebody.turns_to(CHROME, FILM)
    for _ in range(8):
        somebody.works(0.5)
        there = Stay("here", somebody.clock.unix_ms() - 30_000, somebody.clock.unix_ms())
        asides = somebody.following.asides(0, there.end)
        assert without([there], asides) == []
        somebody.rests(6.5)
    assert 0 <= min(part.start for part in asides) - came <= 5 * 60_000


async def test_a_call_in_the_program_for_chats_is_no_chat(somebody: Somebody) -> None:
    """Nobody can tell what it was about."""

    slack = "com.tinyspeck.slackmacgap"
    somebody.turns_to(slack)
    somebody.works(10)
    called = somebody.clock.unix_ms()
    somebody.mac.on_a_call = True
    somebody.works(30)
    during = somebody.following.asides(0, somebody.clock.unix_ms())
    somebody.mac.on_a_call = False
    somebody.works(2)
    after = somebody.following.asides(0, now := somebody.clock.unix_ms())
    assert sum(part.end - part.start for part in during) <= 15 * 60_000
    assert max(part.end for part in during) <= called + 5 * 60_000
    [since] = after[len(during) :]
    assert since.end == now and 0 <= 2 * 60_000 - (since.end - since.start) <= 10_000


async def test_the_first_minutes_of_a_film_count_from_when_it_came(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(12)
    came = somebody.clock.unix_ms()
    somebody.turns_to(CHROME, FILM)
    somebody.works(2)
    now = somebody.clock.unix_ms()
    assert somebody.following.asides(0, now) == [Stretch(max(came, now // 300_000 * 300_000), now)]


async def test_letters_in_a_browser_are_no_work_either_although_it_says_no_more_of_them(
    somebody: Somebody,
) -> None:
    somebody.goal = "Write the parser"
    somebody.turns_to(CHROME, InFront(tab=TabInfo(tab_id=1, title="", url="", page="letters")))
    somebody.works(20)
    assert somebody.following.aside and somebody.following.piece is None
    [film] = without([Stay("here", 0, somebody.clock.unix_ms())], somebody.following.asides(0, 2**50))
    assert film.end <= somebody.clock.unix_ms() - 19 * 60_000
    somebody.goal = "Answer the mails"
    somebody.works(1)
    assert not somebody.following.aside


@pytest.mark.parametrize(
    ("goal", "program", "title"),
    [
        ("写解析器", CHROME, "编译原理第三讲：解析器怎么写"),
        ("Learn SQL", CHROME, "SQL Tutorial - Full Database Course for Beginners"),
        ("Answer the mails", MAIL, ""),
    ],
)
async def test_what_is_about_the_goal_is_work_wherever_it_is(
    somebody: Somebody, goal: str, program: str, title: str
) -> None:
    shows = page("https://www.youtube.com", title, "video") if title else None
    somebody.goal = goal
    somebody.turns_to(program, shows)
    somebody.works(20)
    assert not somebody.following.aside
    assert somebody.following.piece is not None
    assert somebody.following.asides(0, somebody.clock.unix_ms()) == []
    somebody.goal = "Clean up the kitchen plans"
    somebody.works(20)
    assert somebody.following.aside


# -- the last word -----------------------------------------------------------


async def test_without_an_estimate_nobody_can_say_that_it_was_different(
    somebody: Somebody, database: SQLiteDatabase
) -> None:
    somebody.turns_to(CODE, file())
    somebody.works(20)
    now = somebody.clock.unix_ms()
    assert somebody.following.of(0, now).estimated
    somebody.wanted = False
    somebody.following.changed()
    assert not somebody.following.of(0, now).estimated
    assert somebody.following.hear(SaidAct(word="hard")) is None
    assert somebody.following.hear(SaidAct(word="hard", start=now - 60_000, end=now)) is None
    await somebody.following.close()
    rows = await database.read(lambda c: c.execute("SELECT COUNT(*) FROM estimate_said").fetchone())
    assert rows[0] == 0


# -- which programs say nothing ----------------------------------------------


async def test_a_program_is_silent_for_as_long_as_it_is_in_front_and_somebody_wants_to_know(
    somebody: Somebody,
) -> None:
    began = somebody.clock.unix_ms()
    somebody.turns_to(SAFARI)
    somebody.works(10)
    somebody.turns_to(CODE, file())
    somebody.works(9)
    assert somebody.silent.most_since(began) == "Safari"
    somebody.turns_to(SAFARI)
    somebody.looks()
    somebody.wanted = False
    somebody.following.changed()
    somebody.works(30)
    assert somebody.silent.most_since(began) == ""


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
    assert somebody.names.digest("github.com/somebody/secretproject") in digests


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
    before = somebody.names.digest("github.com/a/parser")
    maintenance = StorageMaintenance(database, storage_root=tmp_path, clock=somebody.clock)
    maintenance.when_erased("derived", somebody.following.erased)
    await maintenance.erase(("derived",))
    told = somebody.following.estimate.day(0, somebody.clock.unix_ms() + 1)
    assert (told.fives, told.pieces) == ((), ())
    assert somebody.names.digest("github.com/a/parser") != before
    somebody.works(12)
    assert somebody.following.going().deep, "it goes on with what is in front"
    await somebody.following.close()
    again = await Somebody(database, somebody.clock).begins()
    assert again.names.digest("x") == somebody.names.digest("x"), "the key was kept"


@pytest.mark.parametrize("how", ["forgotten", "erased", "erased elsewhere"])
async def test_what_is_in_front_is_told_under_its_new_name_at_once(
    somebody: Somebody, database: SQLiteDatabase, tmp_path: Path, how: str
) -> None:
    """And nothing is left of what was in front, or was silent, or was a place to go back to."""

    somebody.turns_to(SAFARI)
    somebody.works(1)
    somebody.turns_to(CODE, file())
    somebody.works(20)
    before = somebody.names.digest("github.com/a/parser")
    assert somebody.following.stands().since is not None and somebody.places.now is not None
    forgotten = somebody.clock.unix_ms()
    match how:
        case "forgotten":
            await somebody.following.begin_anew()
        case "erased":
            async with somebody.following.erased():
                await database.transaction(lambda c: c.execute("DELETE FROM estimate_pieces"))
        case "erased elsewhere":
            await somebody.following.forget_between(0, forgotten)
    assert somebody.silent.not_connected() == []
    if how != "forgotten":
        assert somebody.places.last(lambda start, end: []) is None
    somebody.mac.locked = True
    somebody.looks()
    assert somebody.following.stands().since is None, "the page does not remember it either"
    somebody.mac.locked = False
    somebody.works(17)
    piece = somebody.following.piece
    assert piece is not None and piece.start_ms >= forgotten
    assert (somebody.names.digest("github.com/a/parser") == before) is (how == "erased elsewhere")


async def test_whoever_forgets_yesterday_loses_nothing_of_today(somebody: Somebody) -> None:
    """Except what the page still says of yesterday, if nobody has been there since."""

    somebody.turns_to(CODE, file("github.com/a/lexer", "lexer.py"))
    somebody.works(20)
    first, until = somebody.clock.unix_ms() - 8 * HOUR_MS, somebody.clock.unix_ms() + 1
    before = somebody.following.stands()
    somebody.mac.locked = True
    somebody.rests(60)
    somebody.looks()
    assert somebody.following.stands() == before != FocusFacts(0, unknown="too little seen")
    await somebody.following.forget_between(first, until)
    somebody.looks()
    assert somebody.following.stands() == FocusFacts(0, unknown="too little seen")

    somebody.mac.locked = False
    somebody.turns_to(SAFARI)
    somebody.works(4)
    somebody.turns_to(CODE, file())
    somebody.works(20)
    known = somebody.following.piece, somebody.places.now, somebody.silent.not_connected()
    await somebody.following.forget_between(first, until)
    assert (somebody.following.piece, somebody.places.now, somebody.silent.not_connected()) == known
    somebody.works(5)
    piece = somebody.following.piece
    assert piece is not None and known[0] is not None and piece.start_ms == known[0].start_ms


async def test_no_program_was_silent_on_a_day_that_was_erased(somebody: Somebody) -> None:
    """Neither the one that is in front, nor one that was before."""

    first = somebody.clock.unix_ms()
    somebody.turns_to(SAFARI)
    somebody.works(20)
    until = somebody.clock.unix_ms()
    assert somebody.silent.most_since(first) == "Safari"
    await somebody.following.forget_between(first, until)
    assert somebody.silent.most_since(first) == ""
    somebody.works(20)
    somebody.turns_to(CODE, file())
    somebody.works(1)
    await somebody.following.forget_between(first, until)
    assert somebody.silent.most_since(until) == "Safari", "since then it was"
    await somebody.following.forget_between(first, somebody.clock.unix_ms())
    assert somebody.silent.most_since(until) == ""


async def test_what_was_erased_an_hour_ago_elsewhere_is_no_place_to_go_back_to(somebody: Somebody) -> None:
    somebody.turns_to(CODE, file(path="before.py"))
    somebody.works(20)
    until = somebody.clock.unix_ms()
    first = until - 8 * HOUR_MS
    somebody.works(5)
    assert somebody.places.now is not None
    await somebody.following.forget_between(first, until)
    assert somebody.places.last(lambda start, end: []) is None, "they were there since then"
    somebody.works(1)
    assert somebody.places.now is not None, "and they still are"
    somebody.turns_to(CODE, file(path="after.py"))
    somebody.works(30)
    somebody.turns_to(TERMINAL)
    await somebody.following.forget_between(first, until)
    place = somebody.places.last(lambda start, end: [])
    assert place is not None and place.path == "after.py"
