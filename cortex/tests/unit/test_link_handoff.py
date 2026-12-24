"""Going on at the Mac somebody has come to with what was open at the one they come from."""

from __future__ import annotations

import asyncio
import contextlib
import signal
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import DayView, OpenFile, OpenPage, PickUp
from cortex.link.shared import goal_key
from cortex.services.following.onward import _At
from cortex.services.following.places import Place
from cortex.services.handoff import _File, _is_clean, _Workspace
from cortex.services.keeping.week import DAYS
from cortex.tests.link.driver import until
from cortex.tests.support.linked import Patient, WholeMac, two_whole
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser, Editor, Tab
from cortex.tests.unit.keeping.test_rows import visit

MINUTE = 60.0
THESIS = "github.com/me/thesis"


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture(autouse=True)
def the_relay_may_have_another_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Time is played here, and the relay goes by the real one."""

    for module in ("stamps", "books", "node"):
        monkeypatch.setattr(f"cortex.link.{module}.MAX_APART_MS", 24 * 3_600_000)


class Reader(Browser):
    """A browser that says which pages are open in it."""

    def __init__(self, mac: WholeMac, *pages: str) -> None:
        super().__init__(mac.clock, Tab(1, "One", "https://a.org/one"))
        self.pages = [
            {
                "url": f"https://a.org/{page}", "title": f"The {page}", "detail": "page 8 of 24",
                "seen": mac.clock.unix_ms() - 1_000 * number,
            }
            for number, page in enumerate(pages)
        ]

    def workspace(self) -> dict[str, Any]:
        return {"pages": self.pages}


class Writer(Editor):
    """An editor with a file in front, in a repository that others may have open, too."""

    def __init__(self, mac: WholeMac, *, at_line: int | None = None, repository: str = THESIS) -> None:
        super().__init__(mac.clock, "src/other.py", repository=repository)
        self.at_line = at_line

    def workspace(self) -> dict[str, Any]:
        file = {
            "repository": self.repository, "path": "src/parser.py", "line": self.at_line,
            "branch": "lexer",
        }  # fmt: skip
        return super().workspace() | ({"file": file} if self.at_line else {})


@pytest.fixture
async def macs(tmp_path: Path, relay: str) -> AsyncIterator[tuple[WholeMac, WholeMac]]:
    """The MacBook that somebody comes from, and the Mac Studio that they come to."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await book.sharing.choose("workspace", True)
        yield book, studio


async def rests(mac: WholeMac) -> None:
    """Their hands lie still for a moment, at the Mac they are at."""

    await mac.is_used(20)
    await mac.parts.handoff.look()


def day(mac: WholeMac) -> DayView:
    return mac.window.day


async def offers(mac: WholeMac, *titles: str) -> tuple[PickUp, ...]:
    """Wait until these rows are under the day there."""

    await until(lambda: [row.title for row in day(mac).pick_up] == [*titles])
    return day(mac).pick_up


# -- there and back -----------------------------------------------------------------------


async def test_what_was_open_there_is_opened_here_with_one_press_and_taken_back(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper", "talk"))
    await book.mac.comes(Writer(book, at_line=88))
    chrome, code = Browser(studio.clock, Tab(1, "One", "https://a.org/one")), Writer(studio)
    await studio.mac.comes(chrome)
    await studio.mac.comes(code)
    await rests(book)

    rows = await offers(studio, "parser.py, line 88", "The paper", "The talk")
    await until(lambda: day(studio).continue_from == "MacBook")
    rows = day(studio).pick_up
    assert [(row.detail, row.href, row.note) for row in rows] == [
        ("on lexer", None, None), ("page 8 of 24", "https://a.org/paper", None),
        ("page 8 of 24", "https://a.org/talk", None),
    ]  # fmt: skip
    assert day(book).pick_up == (), "its own offer is nothing to itself"

    studio.window.say("PICK_UP_ACT", ids=[row.id for row in rows], request_id="press")
    card = await studio.window.sees("done")
    assert chrome.addresses[1:] == ["https://a.org/paper", "https://a.org/talk"]
    assert (code.file.path, code.file.first) == ("src/parser.py", 88)
    assert book.window.views == [], "a press here does nothing there"
    await until(lambda: day(studio).continue_from is None)

    await studio.window.press("undo", card)
    await until(lambda: chrome.addresses == ["https://a.org/one"])
    await until(lambda: code.file.path == "src/other.py")


async def test_a_row_that_cannot_be_opened_says_why(macs: tuple[WholeMac, WholeMac]) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper"))
    await book.mac.comes(Writer(book, at_line=88))
    await rests(book)

    rows = await offers(studio, "parser.py, line 88", "The paper")
    assert [row.note for row in rows] == ["No editor is connected", "No browser is connected"]
    assert day(studio).continue_from is None

    await studio.mac.comes(Writer(studio, repository="github.com/me/another"))
    await until(lambda: day(studio).pick_up[0].note == "Open its project in the editor first")
    studio.window.say("PICK_UP_ACT", ids=[day(studio).pick_up[0].id], request_id="press")
    await asyncio.sleep(0.05)
    assert studio.window.views == [], "nothing is agreed to that cannot be done"

    code = Writer(studio)
    code.name = "editor_window_2"
    await studio.mac.comes(code)
    await until(lambda: day(studio).pick_up[0].note is None)
    await studio.mac.chooses(execution_mode="suggest_only")
    await until(lambda: {row.note for row in day(studio).pick_up} >= {"Cortex only shows things"})


# -- beside what somebody can go on with here -------------------------------------------------


def place(name: str, line: int) -> Place:
    return Place(name, path=f"src/{name}", repository=THESIS, line=line)


async def was_here_yesterday(mac: WholeMac, *, chosen: bool) -> None:
    """They were in one file with their goal, and perhaps have chosen another to begin with."""

    onward, yesterday = mac.parts.onward, mac.clock.unix_ms() - 24 * 3_600_000
    mac.window.say("GOAL_SET", title="Write the parser")
    await until(lambda: mac.parts.goals.title == "Write the parser")
    onward._goals = {goal_key("Write the parser"): _At(place("tree.py", 12), yesterday)}
    onward._chosen = _At(place("lexer.py", 7), yesterday) if chosen else None
    mac.parts.today.changed()


async def test_where_they_wanted_to_begin_stands_before_the_pages(tmp_path: Path) -> None:
    mac = Mac(tmp_path)
    browser, code = Browser(mac.clock), Editor(mac.clock, "src/other.py", repository=THESIS)
    await mac.begins(browser, code)
    onward, yesterday = mac.parts.onward, mac.clock.unix_ms() - 24 * 3_600_000
    onward._chosen = _At(place("lexer.py", 7), yesterday)
    browser.say("ACTIVITY_SYNC", activities=[visit("talk", last_visited=mac.clock.unix_ms())])
    await until(lambda: [r.title for r in mac.window.day.pick_up] == ["lexer.py, line 7", "The talk"])
    rows = mac.window.day.pick_up
    mac.window.say("PICK_UP_ACT", ids=[row.id for row in rows], request_id="press")
    await mac.window.sees("done")
    assert (code.file.path, code.file.first) == ("src/lexer.py", 7)
    assert "talk" in browser.addresses[-1]
    await until(lambda: [row.title for row in mac.window.day.pick_up] == ["The talk"])
    await mac.ends()


async def test_a_page_they_wanted_to_begin_with_is_one_row(tmp_path: Path) -> None:
    mac = Mac(tmp_path)
    browser, now = Browser(mac.clock), mac.clock.unix_ms()
    await mac.begins(browser)
    page = Place("The talk", url="https://example.com/talk")
    mac.parts.onward._chosen = _At(page, now - 24 * 3_600_000)
    browser.say("ACTIVITY_SYNC", activities=[
        visit("talk", last_visited=now), visit("paper", last_visited=now - 60_000),
    ])
    await until(lambda: [row.title for row in mac.window.day.pick_up] == ["The talk", "The paper"])
    await mac.ends()


async def test_whoever_has_just_come_sees_what_they_come_from_and_what_they_have_wished(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    await studio.mac.comes(Browser(studio.clock))
    await studio.mac.comes(Writer(studio))
    await was_here_yesterday(studio, chosen=False)
    await offers(studio, "tree.py, line 12")
    await book.mac.comes(Reader(book, "paper"))
    await rests(book)
    await offers(studio, "The paper")
    assert day(studio).continue_from == "MacBook", "nobody has asked for the other one"

    await was_here_yesterday(studio, chosen=True)
    await offers(studio, "lexer.py, line 7", "The paper")
    assert day(studio).continue_from is None, "one of them is from here"
    [_, paper] = day(studio).pick_up
    studio.window.say("PICK_UP_ACT", ids=[paper.id], request_id="press")
    await offers(studio, "lexer.py, line 7", "tree.py, line 12", "The paper")


# -- when it is told ------------------------------------------------------------------------


async def test_nothing_is_told_unless_somebody_shares_it(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        reader = Reader(book, "paper")
        asked: list[int] = []
        reader.workspace = lambda: asked.append(1) or {}  # type: ignore[method-assign, func-returns-value]
        await book.mac.comes(reader)
        await rests(book)
        assert not asked and studio.link.offered() is None


async def test_whoever_shares_it_no_longer_takes_back_what_was_told(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper"))
    await rests(book)
    await offers(studio, "The paper")
    await book.sharing.choose("workspace", False)
    await book.parts.handoff.look()
    await offers(studio)


@contextlib.asynccontextmanager
async def goes_on(mac: WholeMac, *loops: str) -> AsyncIterator[None]:
    """These run by themselves, as in the daemon."""

    running = [asyncio.create_task(mac.parts.loops()[name]()) for name in loops]
    try:
        yield
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def test_the_switch_takes_it_back_at_once_also_when_cortex_was_started_again_since(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper"))
    await rests(book)
    await offers(studio, "The paper")
    await book.dies()
    await book.begins()
    await until(lambda: book.is_up)
    async with goes_on(book, "handoff"):
        await asyncio.sleep(0.05)
        assert studio.link.offered() is not None
        await book.parts.macs.share("workspace", False)
        await until(lambda: studio.link.offered() is None, within=3)
    await offers(studio)


async def test_what_never_went_out_is_not_taken_for_told(macs: tuple[WholeMac, WholeMac]) -> None:
    """The connection is gone for a moment, and this Mac may still speak. Nothing is another then,
    neither the file nor the line."""

    book, studio = macs
    await book.mac.comes(Writer(book, at_line=88))
    await book.is_used(20)
    driver = book.link._driver
    assert driver is not None and driver._line is not None
    driver._line.cut()
    await until(lambda: not book.is_up)
    assert book.link.speaks
    await book.parts.handoff.look()
    await until(lambda: book.is_up)
    await rests(book)
    await offers(studio, "parser.py, line 88")

    # Or it was on its way when the connection broke, and nobody knows that.
    [writer] = [one for one in book.mac._there if isinstance(one, Writer)]
    writer.at_line, line, lost = 90, driver._line, []
    line.say = lost.append  # type: ignore[method-assign, assignment]
    book.clock.passes(40)
    book.mac.played.was_left(20)
    await book.parts.handoff.look()
    assert "head" in [letter["op"] for letter in lost]
    line.cut()
    await until(lambda: not book.is_up)
    await until(lambda: book.is_up)
    await rests(book)
    await offers(studio, "parser.py, line 90")


async def test_only_the_mac_they_are_at_says_what_is_open(macs: tuple[WholeMac, WholeMac]) -> None:
    book, studio = macs
    await studio.sharing.choose("workspace", True)
    await studio.mac.comes(Reader(studio, "another"))
    await book.mac.comes(Reader(book, "paper"))
    await rests(book)
    await offers(studio, "The paper")
    await studio.parts.handoff.look()
    await studio.parts.handoff.tell()
    await asyncio.sleep(0.05)
    assert studio.link.offered() is not None and book.link.offered() is None
    # Once they are at the other one, it is what is open there.
    await book.link.falls_asleep()
    await rests(studio)
    await offers(book, "The another")


async def test_it_is_told_when_their_hands_rest_and_not_again_and_again(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, _ = macs
    asked: list[int] = []
    reader = Reader(book, "paper")
    said = reader.workspace
    reader.workspace = lambda: asked.append(1) or said()  # type: ignore[method-assign, func-returns-value]
    await book.mac.comes(reader)
    await rests(book)
    assert len(asked) == 1
    for _ in range(5):  # They read on, and nothing is touched.
        book.mac.played.wait(10)
        await book.parts.handoff.look()
    assert len(asked) == 1
    for _ in range(8):  # They write, until it was told two minutes ago.
        book.mac.played.wait(10)
        book.mac.played.was_left(1)
        book.link.look_now()
        await until(lambda: book.link.speaks)
        await book.parts.handoff.look()
    assert len(asked) == 2, "somebody may close the lid in the middle of a word"
    book.mac.played.locked = True
    book.mac.played.wait(200)
    await book.parts.handoff.look()
    assert len(asked) == 2


async def test_whoever_closes_the_lid_finds_it_at_the_other_mac(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper"))
    await book.is_used(1)
    book.window.say("MAC_NEWS", "question_1", what="falls asleep")
    await until(lambda: book.window.told("MAC_NEWS") == [{"what": "falls asleep"}])
    assert not book.link.speaks, "macOS may go on now"
    await offers(studio, "The paper")


ALL_WEEK = {day: [[0, 24]] for day in DAYS}


@pytest.mark.parametrize("why", ["not now", "a break", "the quiet hours"])
async def test_while_it_is_quiet_what_is_open_is_told_as_at_any_other_time(
    macs: tuple[WholeMac, WholeMac], why: str
) -> None:
    """Whoever wants to hear nothing, or gets up for ten minutes, is at this Mac as before, and may
    well go on at the other one."""

    book, studio = macs
    reader = Reader(book, "paper")
    await book.mac.comes(reader)
    await rests(book)
    await offers(studio, "The paper")
    if why == "not now":
        await book.parts.quiet.not_now()
    elif why == "a break":
        await book.parts.rest()
    else:
        await book.mac.chooses(quiet_hours=ALL_WEEK)
    await until(lambda: studio.parts.quiet.on and book.parts.quiet.on)

    reader.pages = Reader(book, "talk").pages
    book.mac.played.wait(60)
    await rests(book)
    await offers(studio, "The talk")
    # They write on, and close the lid in the middle of a word.
    reader.pages = Reader(book, "notes").pages
    book.mac.played.was_left(0)
    book.window.say("MAC_NEWS", "question_1", what="falls asleep")
    await offers(studio, "The notes")
    assert studio.parts.quiet.on, "and it was quiet all the time"


async def test_during_a_pause_nobody_is_asked_anything(macs: tuple[WholeMac, WholeMac]) -> None:
    """No browser and no editor, and of the Mac only whether others can see its screen. The page on
    privacy says so."""

    book, studio = macs
    await studio.sharing.choose("workspace", True)
    await book.mac.comes(Reader(book, "paper"))
    await book.mac.comes(Writer(book, at_line=88))
    await rests(book)
    await offers(studio, "parser.py, line 88", "The paper")
    await book.parts.quiet.hold("pause", 60)
    await until(lambda: studio.parts.quiet.paused)
    chrome, code, asked = Browser(studio.clock), Writer(studio), studio.mac.played.asked
    async with goes_on(studio, "today", "sessions", "card", "suggestions", "handoff", "pages"):
        await asyncio.sleep(0.05)
        asked.clear()
        for surface in (chrome, code):
            await studio.mac.comes(surface)
        for what in ("falls asleep", "is awake", "clock was set"):
            studio.window.say("MAC_NEWS", f"about {what}", what=what)
            await until(lambda what=what: {"what": what} in studio.window.told("MAC_NEWS"))
        for _ in range(3):
            studio.clock.passes(31)
            studio.link.look_now()
            studio.parts.day.look()
            await studio.parts.handoff.look()
            await studio.parts.handoff.tell()
        await asyncio.sleep(0.05)
        questions = ("CONTEXT_REQUEST", "WORKSPACE_REPORT")
        assert not [what for what in questions for one in (chrome, code) if one.told(what)]
        assert {*asked} <= {"others_see_it", "listeners"}, asked
        assert day(studio).pick_up[0].note == "Open its project in the editor first"
        # What was missed is seen to when the pause is over.
        await studio.parts.quiet.resume()
        await until(lambda: day(studio).pick_up[0].note is None)
        assert code.told("WORKSPACE_REPORT")


async def test_nothing_wakes_a_mac_that_has_nobody_to_tell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[float] = []

    async def at_once(every: float, news: asyncio.Event | None = None) -> bool:
        looks.append(every)
        await asyncio.sleep(0)
        return False

    monkeypatch.setattr("cortex.services.handoff.look_again", at_once)
    mac = await WholeMac(tmp_path, "Mac Studio").begins()
    try:
        await mac.sharing.choose("workspace", True)
        async with goes_on(mac, "handoff"):
            await asyncio.sleep(0.05)
        assert not looks
    finally:
        await mac.dies()


async def test_a_program_that_describes_itself_badly_is_left_out(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    reader = Reader(book, "paper")
    reader.pages.append({**reader.pages[0], "url": "https://a.org/secret?token=abc", "title": "Secret"})
    await book.mac.comes(reader)
    broken = Editor(book.clock, "src/other.py")
    broken.workspace = lambda: {"file": "nonsense"}  # type: ignore[method-assign]
    await book.mac.comes(broken)
    await rests(book)
    await offers(studio, "The paper")


# -- how long it is about that -----------------------------------------------------------------


async def test_later_it_is_one_thing_among_others(macs: tuple[WholeMac, WholeMac]) -> None:
    book, studio = macs
    await book.mac.comes(Reader(book, "paper"))
    chrome = Browser(studio.clock, Tab(1, "One", "https://a.org/one"))
    await studio.mac.comes(chrome)
    now = studio.clock.unix_ms()
    chrome.say(
        "ACTIVITY_SYNC",
        activities=[
            {
                "content_id": page, "platform": "docs", "content_type": "documentation",
                "title": f"The {page}", "url": f"https://a.org/{page}", "position_description": "40% read",
                "duration_spent_s": 300, "last_visited": now + later, "completion_pct": 40,
            }
            for page, later in (("own", 60_000), ("paper", -60_000))
        ],
    )  # fmt: skip
    await offers(studio, "The own", "The paper")
    await rests(book)
    await offers(studio, "The paper")
    # They sit down here, and half an hour later they are at home here again.
    studio.clock.passes(MINUTE)
    for _ in range(31):
        studio.mac.played.wait(MINUTE)
        studio.mac.played.was_left(1)
        studio.parts.day.look()
        if day(studio).table.strokes and studio.clock.unix_ms() % 7 == 0:
            assert day(studio).pick_up[0].title == "The paper"
    studio.parts.today.changed()
    await offers(studio, "The own", "The paper")


async def test_erasing_everything_takes_it_back(macs: tuple[WholeMac, WholeMac]) -> None:
    book, studio = macs
    reader = Reader(book, "paper")
    reader.answers("FORGET_EVERYTHING", forgotten=True)
    await book.mac.comes(reader)
    await rests(book)
    await offers(studio, "The paper")
    await book.parts.erasing.everything(True)
    await offers(studio)


async def test_erasing_everything_from_elsewhere_reaches_the_programs_and_the_offer(
    macs: tuple[WholeMac, WholeMac],
) -> None:
    book, studio = macs
    reader = Reader(book, "paper")
    reader.answers("FORGET_EVERYTHING", forgotten=True)
    await book.mac.comes(reader)
    await rests(book)
    await offers(studio, "The paper")
    await studio.parts.erasing.everything(True)
    await until(lambda: reader.told("FORGET_EVERYTHING"))
    await offers(studio)


# -- what travels ---------------------------------------------------------------------------------


def test_nothing_of_a_workspace_travels_that_is_not_in_this_list() -> None:
    assert set(_Workspace.model_fields) == {"v", "pages", "file"}
    assert set(OpenPage.model_fields) == {"url", "title", "detail", "seen"}
    assert set(_File.model_fields) == set(OpenFile.model_fields) == {
        "repository", "path", "line", "branch"
    }  # fmt: skip


@pytest.mark.parametrize(
    "path", ["/Users/jane/Secret Client/contract.py", "../Secret Client/contract.py", "src\\contract.py"]
)
async def test_a_file_that_is_named_by_its_place_on_the_disk_does_not_travel(
    macs: tuple[WholeMac, WholeMac], path: str
) -> None:
    """Our own editor's extension never says that. An older one may, or another program."""

    book, studio = macs
    writer = Writer(book, at_line=88)
    file = {"repository": THESIS, "path": path, "line": 88, "branch": ""}
    writer.workspace = lambda: {"repositories": [THESIS], "file": file}  # type: ignore[method-assign]
    await book.mac.comes(writer)
    await book.mac.comes(Reader(book, "paper"))
    await rests(book)
    await offers(studio, "The paper")
    offer = studio.link.offered()
    assert offer is not None and offer.workspace is not None
    assert "contract" not in str(dict(offer.workspace))


async def test_the_name_of_a_repository_does_not_travel(macs: tuple[WholeMac, WholeMac]) -> None:
    book, studio = macs
    await book.mac.comes(Writer(book, at_line=88))
    await rests(book)
    await until(lambda: studio.link.offered() is not None)
    offer = studio.link.offered()
    assert offer is not None and offer.workspace is not None
    assert "thesis" not in str(dict(offer.workspace)) and "github" not in str(dict(offer.workspace))


@pytest.mark.parametrize(
    "file",
    [
        {"path": "../../etc/passwd"}, {"path": "/etc/passwd"}, {"path": "src//parser.py"},
        {"path": "src\\parser.py"}, {"path": "a\0b"}, {"line": 0}, {"repository": THESIS}, {"path": ""},
    ],
)  # fmt: skip
async def test_a_file_that_leads_out_of_its_project_is_not_opened(
    macs: tuple[WholeMac, WholeMac], file: dict[str, Any]
) -> None:
    """The others are this person's own Macs. Whoever has one of them in their hands still opens
    nothing here."""

    book, studio = macs
    await studio.mac.comes(Writer(studio))
    label = book.link.label(f"repository/{THESIS}")
    good = {"repository": label, "path": "src/parser.py", "line": 88, "branch": ""}
    await book.is_used(1)
    await book.link.left_off({"v": 1, "pages": [], "file": {**good, **file}})
    await until(lambda: studio.link.offered() is not None)
    await studio.parts.handoff.look_what_is_open_here()
    rows = studio.parts.handoff.rows(studio.clock.unix_ms())[0]
    assert all(row.note for row in rows)
    assert not await studio.parts.handoff.take([row.id for row in rows])


@pytest.mark.parametrize(
    ("address", "clean"),
    [
        ("https://a.org/paper", True), ("https://www.youtube.com/watch?v=abc&t=90", True),
        ("https://a.org/doc#page=8", True), ("https://a.org/doc#slide=id.g1", True),
        ("https://a.org/paper?utm_source=x", False), ("https://a.org/?token=abc", False),
        ("https://a.org/doc#access_token=abc", False), ("https://me:secret@a.org/", False),
        ("ftp://a.org/", False), ("javascript:alert(1)", False), ("https://", False),
        ("https://[broken/", False), ("https://a.org/?page=8&key", False),
    ],
)  # fmt: skip
def test_an_address_with_more_in_it_than_a_page_does_not_travel(address: str, clean: bool) -> None:
    assert _is_clean(address) is clean
