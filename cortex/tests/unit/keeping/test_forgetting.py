"""Everything is erased in browsers and editors too, also in those that were not open."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import pytest

from cortex.libs.ports.clients import Kind
from cortex.services.keeping import forgetting
from cortex.services.keeping.forgetting import KEEPS_MS, Forgetting
from cortex.tests.support.clients import FakeClient, FakeClients, browser, editor
from cortex.tests.support.shelf import Shelf
from cortex.tests.support.socket import settled
from cortex.tests.unit.keeping.conftest import Time

FORGET, SOME_DAYS = "FORGET_EVERYTHING", "FORGET_DAYS"
DAYS = 24 * 60
"""In minutes."""


class Desk:
    """Cortex, the programs that are connected to it, and what it notes."""

    def __init__(self, shelf: Shelf, clock: Time) -> None:
        self.shelf = shelf
        self.clock = clock
        self.there = FakeClients()
        self.notes: list[str] = []
        self.forgetting = self._new()

    def _new(self) -> Forgetting:
        return Forgetting(
            self.shelf, self.clock, self.there,
            lambda work, name: asyncio.create_task(work, name=name), self.notes.append,
        )  # fmt: skip

    async def starts_again(self) -> None:
        """Another Cortex, to which nobody has connected yet."""

        self.clock.restart()
        for client in list(self.there.there):
            self.there.goes(client)
        self.forgetting = self._new()
        await self.forgetting.load()

    async def comes(
        self, client: FakeClient, answer: Callable[[], Mapping[str, Any]] | None = None,
        knows: tuple[str, ...] = (FORGET, SOME_DAYS),
    ) -> FakeClient:
        """It connects, on a line of its own each time. Without an ``answer`` it does whatever is
        asked of it, if it ``knows`` the question."""

        line = replace(client, asked=[], heard=[], answers=dict(client.answers))

        def forgets(question: str, what: Mapping[str, Any]) -> Mapping[str, Any]:
            line.say(question, what)
            return answer() if answer else {"forgotten": True}

        for question in knows:
            line.answers.setdefault(question, partial(forgets, question))
        self.there.comes(line)
        await self.forgetting.came(line)
        await settled()
        return line

    async def goes(self, *lines: FakeClient) -> None:
        for line in lines:
            self.there.goes(line)


@pytest.fixture
def desk(shelf: Shelf, clock: Time) -> Desk:
    return Desk(shelf, clock)


def edge(name: str = "edge_1") -> FakeClient:
    return browser(name, "edge")


def cursor(name: str = "cursor_1") -> FakeClient:
    return FakeClient(name, "vscode", program="Cursor")


async def test_nobody_is_asked_before_somebody_wants_it(desk: Desk) -> None:
    line = await desk.comes(browser())
    assert (line.asked, desk.forgetting.since) == ([], 0)


async def test_whoever_is_there_is_asked_at_once(desk: Desk) -> None:
    lines = [await desk.comes(browser()), await desk.comes(editor())]
    desk.clock.passes(1)
    assert await desk.forgetting.everything() == ()
    assert [line.asked for line in lines] == [[FORGET], [FORGET]]
    assert desk.forgetting.since == desk.clock.unix_ms()
    assert sorted(desk.notes) == [
        "Chrome has erased what it had kept.", "VS Code has erased what it had kept."
    ]


async def test_whoever_was_not_open_is_asked_as_soon_as_it_is_and_only_once(desk: Desk) -> None:
    await desk.goes(await desk.comes(edge()))
    assert await desk.forgetting.everything() == (
        "Edge was not open.", "It follows as soon as it is."
    )
    desk.clock.passes(3 * DAYS)
    line = await desk.comes(edge())
    assert line.asked == [FORGET]
    # It says once more who it is, because it has just forgotten everything.
    await desk.forgetting.came(line)
    await desk.goes(line)
    desk.clock.passes(3 * DAYS)
    assert (await desk.comes(edge())).asked == []
    assert line.asked == [FORGET]


async def test_what_the_programs_tell_from_after_a_moment_still_counts(desk: Desk) -> None:
    """Everything was erased then, on another Mac. What somebody has done here since is theirs."""

    line = await desk.comes(edge())
    moment = desk.clock.unix_ms() - 60_000
    assert await desk.forgetting.everything(before=moment) == ()
    assert line.asked == [FORGET] and desk.forgetting.since == moment
    await desk.starts_again()
    assert desk.forgetting.since == moment


async def test_of_one_day_they_forget_what_was_on_it_and_no_more(desk: Desk) -> None:
    """Also one that was not open, whatever else was erased until it is, and one that nobody knew."""

    here = await desk.comes(browser())
    await desk.goes(await desk.comes(edge()))
    assert await desk.forgetting.day(1_000, 2_000) == ("Edge was not open.", "It follows as soon as it is.")
    assert here.told(SOME_DAYS) == [{"between": [[1_000, 2_000]]}] and here.told(FORGET) == []
    assert desk.notes == ["Chrome has erased that day, too."]
    await desk.starts_again()
    await desk.forgetting.day(5_000, 6_000)
    await desk.forgetting.day(2_000, 3_000)
    missed = [{"between": [[1_000, 3_000], [5_000, 6_000]]}]
    assert (await desk.comes(edge())).told(SOME_DAYS) == missed
    assert (await desk.comes(cursor())).told(SOME_DAYS) == missed
    assert (await desk.comes(browser())).told(SOME_DAYS) == [{"between": [[2_000, 3_000], [5_000, 6_000]]}]
    assert desk.forgetting.since == 0, "they still tell what is from another day"
    await desk.starts_again()
    for client in (edge(), cursor(), browser()):
        assert (await desk.comes(client)).asked == []


async def test_who_has_to_forget_everything_is_not_asked_for_a_day(desk: Desk) -> None:
    """And whoever has done so has nothing of any day before."""

    await desk.goes(await desk.comes(edge()), await desk.comes(browser()))
    await desk.forgetting.day(1_000, 2_000)
    await desk.forgetting.everything()
    line = await desk.comes(edge())
    assert line.asked == [FORGET]
    await desk.forgetting.day(3_000, 4_000)
    assert line.asked == [FORGET, SOME_DAYS] and line.told(SOME_DAYS) == [{"between": [[3_000, 4_000]]}]
    assert (await desk.comes(browser())).asked == [FORGET]
    assert (await desk.comes(browser())).asked == []


async def test_one_that_is_too_old_for_the_question_keeps_all_and_is_asked_again(desk: Desk) -> None:
    """After an update a browser goes on with the old extension until somebody starts it anew. It must
    not take one day for everything."""

    old = await desk.comes(browser(), knows=(FORGET,))
    assert await desk.forgetting.day(1_000, 2_000) == (
        "Chrome has not said that it has erased that day. Cortex asks it again.",
    )
    assert old.asked == [SOME_DAYS] and old.heard == []
    await desk.goes(old)
    assert (await desk.comes(browser())).told(SOME_DAYS) == [{"between": [[1_000, 2_000]]}]
    assert (await desk.comes(browser())).asked == []


async def test_a_day_that_nobody_has_forgotten_is_asked_for_again(desk: Desk) -> None:
    line = await desk.comes(browser(), dict)
    assert await desk.forgetting.day(1_000, 2_000) == (
        "Chrome has not said that it has erased that day. Cortex asks it again.",
    )
    await desk.goes(line)
    assert (await desk.comes(browser())).asked == [SOME_DAYS]
    await desk.goes(await desk.comes(edge()))
    await desk.forgetting.day(desk.clock.unix_ms(), desk.clock.unix_ms() + 1)
    desk.clock.passes(KEEPS_MS / 60_000 + 1)
    await desk.forgetting.tidy()
    assert (await desk.comes(edge())).asked == [], "nobody has anything left of so long ago"


async def test_a_new_start_of_cortex_changes_nothing_about_that(desk: Desk) -> None:
    await desk.comes(browser())
    await desk.goes(await desk.comes(edge()))
    await desk.forgetting.everything()
    since = desk.forgetting.since
    await desk.starts_again()
    assert desk.forgetting.since == since
    assert (await desk.comes(edge())).asked == [FORGET]
    assert (await desk.comes(browser())).asked == [], "it has done so already"
    await desk.starts_again()
    assert (await desk.comes(edge())).asked == []


async def test_a_program_that_nobody_knew_is_asked_too(desk: Desk) -> None:
    """It may have been here before Cortex wrote down who is."""

    assert await desk.forgetting.everything() == ()
    assert (await desk.comes(edge())).asked == [FORGET]


@pytest.mark.parametrize("answer", [{}, {"forgotten": False}, {"forgotten": "yes"}])
async def test_only_who_says_that_it_has_done_it_has_done_it(
    desk: Desk, answer: dict[str, Any]
) -> None:
    line = await desk.comes(browser(), lambda: answer)
    await desk.comes(editor())
    assert await desk.forgetting.everything() == (
        "Chrome has not said that it has erased everything. Cortex asks it again.",
    )
    await desk.forgetting.came(line)
    await settled()
    assert line.asked == [FORGET], "not while it stays, or it could go on for ever"
    await desk.goes(line)
    assert (await desk.comes(browser())).asked == [FORGET]


@dataclass
class Slow(FakeClient):
    """Answers each question when the test says so."""

    questions: list[asyncio.Future[Mapping[str, Any]]] = field(default_factory=list)

    async def ask(
        self, what: str, payload: Mapping[str, Any] | None = None, *, within: float
    ) -> Mapping[str, Any]:
        self.asked.append(what)
        self.questions.append(asyncio.get_running_loop().create_future())
        async with asyncio.timeout(within):
            return await self.questions[-1]


@pytest.fixture
def impatient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(forgetting, "WITHIN", 0.05)


@pytest.mark.usefixtures("impatient")
async def test_an_answer_that_takes_long_counts_as_well(desk: Desk) -> None:
    line = Slow("browser_1", "chrome")
    desk.there.comes(line)
    assert await desk.forgetting.everything() == (
        "Chrome has not said that it has erased everything. Cortex asks it again.",
    )
    line.questions[0].set_result({"forgotten": True})
    await settled()
    assert desk.notes == ["Chrome has erased what it had kept."]
    await desk.goes(line)
    assert (await desk.comes(browser())).asked == []


@pytest.mark.usefixtures("impatient")
async def test_an_answer_counts_only_for_the_time_for_which_it_was_asked(desk: Desk) -> None:
    line = Slow("browser_1", "chrome")
    desk.there.comes(line)
    await desk.forgetting.everything()
    desk.clock.passes(1)
    await desk.forgetting.everything()
    line.questions[0].set_result({"forgotten": True})
    await settled()
    assert desk.notes == []
    await desk.goes(line)
    assert (await desk.comes(browser())).asked == [FORGET]


@pytest.mark.usefixtures("impatient")
async def test_who_comes_and_does_it_while_others_are_waited_for_is_not_named(desk: Desk) -> None:
    await desk.goes(await desk.comes(edge()))
    desk.there.comes(Slow("browser_1", "chrome"))
    asked = asyncio.create_task(desk.forgetting.everything())
    await settled()
    assert (await desk.comes(edge())).asked == [FORGET]
    assert await asked == (
        "Chrome has not said that it has erased everything. Cortex asks it again.",
    )


async def test_what_was_done_for_an_earlier_time_does_not_count_for_a_later_one(desk: Desk) -> None:
    line = await desk.comes(browser())
    await desk.goes(await desk.comes(edge()))
    await desk.forgetting.everything()
    await desk.goes(await desk.comes(edge()))
    desk.clock.passes(DAYS)
    assert await desk.forgetting.everything() == (
        "Edge was not open.", "It follows as soon as it is."
    )
    assert line.asked == [FORGET, FORGET]
    assert (await desk.comes(edge())).asked == [FORGET]


async def test_nobody_is_asked_for_what_is_long_gone(desk: Desk) -> None:
    await desk.goes(await desk.comes(edge()), await desk.comes(browser()))
    await desk.forgetting.everything()
    desk.clock.passes(KEEPS_MS / 60_000)
    await desk.forgetting.tidy()
    assert (await desk.comes(edge())).asked == [FORGET]
    desk.clock.passes(1)
    await desk.forgetting.tidy()
    assert (await desk.comes(browser())).asked == []
    assert desk.forgetting.since == 0


async def test_whoever_has_not_been_here_for_long_is_not_named(desk: Desk) -> None:
    await desk.goes(await desk.comes(edge()))
    desk.clock.passes(DAYS)
    await desk.goes(await desk.comes(browser()))
    desk.clock.passes(KEEPS_MS / 60_000)
    await desk.forgetting.tidy()
    assert await desk.forgetting.everything() == (
        "Chrome was not open.", "It follows as soon as it is."
    )


@pytest.mark.parametrize(
    ("there", "away", "says"),
    [
        ([], ["edge", "chrome"], "Chrome and Edge were not open. They follow as soon as they are."),
        ([], ["vscode", "vscode"], "VS Code was not open. It follows as soon as it is."),
        # No profile reaches another one, but a window erases for those that are closed.
        (["chrome"], ["chrome"], "Another profile of Chrome was not open. It follows as soon as it is."),
        (
            ["chrome"], ["chrome", "chrome"],
            "Other profiles of Chrome were not open. They follow as soon as they are.",
        ),
        (
            ["chrome"], ["chrome", "edge", "vscode"],
            "Edge, VS Code and another profile of Chrome were not open. They follow as soon as they are.",
        ),
        (["vscode"], ["vscode", "vscode"], ""),
    ],
)  # fmt: skip
async def test_whoever_was_not_open_is_named_as_a_person_would(
    desk: Desk, there: list[Kind], away: list[Kind], says: str
) -> None:
    for number, kind in enumerate(there):
        await desk.comes(FakeClient(f"there_{number}", kind))
    for number, kind in enumerate(away):
        await desk.goes(await desk.comes(FakeClient(f"away_{number}", kind)))
    assert " ".join(await desk.forgetting.everything()) == says


async def test_every_editor_goes_by_its_own_name(desk: Desk) -> None:
    await desk.comes(FakeClient("code_1", "vscode", program="Visual Studio Code"))
    await desk.goes(await desk.comes(cursor()))
    assert await desk.forgetting.everything() == (
        "Cursor was not open.", "It follows as soon as it is."
    )
    assert desk.notes == ["VS Code has erased what it had kept."]


async def test_a_closed_window_is_asked_when_it_is_opened_all_the_same(desk: Desk) -> None:
    """It may have been open, and only its connection was not there."""

    await desk.comes(editor("window_1"))
    await desk.goes(await desk.comes(editor("window_2")))
    await desk.forgetting.everything()
    assert (await desk.comes(editor("window_2"))).asked == [FORGET]


async def test_several_that_say_nothing_are_named_together(desk: Desk) -> None:
    for client in (browser(), browser("browser_2"), editor()):
        await desk.comes(client, dict)
    assert await desk.forgetting.everything() == (
        "Chrome and VS Code have not said that they have erased everything. Cortex asks them again.",
    )


async def test_if_it_cannot_be_written_down_the_person_hears_what_to_do(desk: Desk) -> None:
    await desk.goes(await desk.comes(edge()))
    desk.shelf.broken = True
    assert await desk.forgetting.everything() == (
        "Edge was not open.", "Erase everything once more when it is."
    )
    await desk.goes(await desk.comes(browser()))
    assert " ".join(await desk.forgetting.everything()) == (
        "Chrome and Edge were not open. Erase everything once more when they are."
    )


async def test_who_was_here_is_written_down_once_a_day(desk: Desk) -> None:
    written: list[str] = []
    keep = desk.shelf.set_json

    async def count(key: str, value: dict[str, Any]) -> None:
        written.append(key)
        await keep(key, value)

    desk.shelf.set_json = count  # type: ignore[method-assign]
    for _ in range(3):
        await desk.goes(await desk.comes(browser()))
        desk.clock.passes(60)
    assert len(written) == 1
    desk.clock.passes(DAYS)
    await desk.goes(await desk.comes(browser()))
    assert len(written) == 2
