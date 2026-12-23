"""What the editor and the browser have in front of them, and which of them is in front."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    InFront,
    TabInfo,
    TaskContext,
)
from cortex.services.context_engine import Attempts, Programs
from cortex.services.context_engine.known import what_is, who_answers
from cortex.tests.support.clients import FakeClient, FakeClients, browser, desktop, editor
from cortex.tests.support.played import CHROME, CODE, EDGE, TERMINAL

# -- which program it is ----------------------------------------------------


@pytest.mark.parametrize(
    ("program", "app", "answers"),
    [
        (CODE, "vscode", ("vscode",)),
        ("com.microsoft.VSCodeInsiders", "vscode", ("vscode",)),
        ("com.vscodium", "vscode", ("vscode",)),
        ("com.todesktop.230313mzl4w4u92", "vscode", ("vscode",)),
        (CHROME, "chrome", ("chrome",)),
        ("com.google.Chrome.canary", "chrome", ("chrome",)),
        ("company.thebrowser.Browser", "chrome", ("chrome",)),
        (EDGE, "chrome", ("edge",)),
        ("com.microsoft.edgemac.Beta", "chrome", ("edge",)),
        # They are browsers, and nobody in them can answer.
        ("com.apple.Safari", "chrome", ()),
        ("org.mozilla.firefox", "chrome", ()),
        (TERMINAL, "other", ()),
        ("com.apple.dt.Xcode", "other", ()),
        ("com.google.ChromeRemoteDesktop", "other", ()),
        ("", "other", ()),
    ],
)
def test_a_program_is_known_by_the_name_macos_has_for_it(
    program: str, app: str, answers: tuple[str, ...]
) -> None:
    assert (what_is(program), who_answers(program)) == (app, answers)


# -- asking -----------------------------------------------------------------

FILE = {
    "file_path": "/work/parser.py",
    "visible_range": [70, 110],
    "diagnostics": [{"severity": "error", "message": "bad", "line": 88}],
}
TABS: dict[str, Any] = {
    "active_tab_title": "str.split",
    "active_tab_url": "https://docs.python.org",
    "all_tabs": [
        {
            "tab_id": 7, "page": "aaaa000000000007", "title": "str.split",
            "url": "https://docs.python.org", "tab_type": "documentation", "is_active": True,
        }
    ],
}  # fmt: skip


def says(client: FakeClient, answer: Mapping[str, Any]) -> FakeClient:
    client.answers["CONTEXT_REQUEST"] = lambda _: answer
    return client


def programs(*clients: FakeClient, front: str = CODE) -> Programs:
    return Programs(FakeClients(*clients), lambda: front, FakeClock(wall_unix_ms=5_000))


async def test_only_the_program_in_front_is_asked() -> None:
    code = says(editor(), {"editor_context": FILE})
    chrome = says(browser(), {"browser_context": TABS})
    edge = says(browser("e", "edge"), {"browser_context": TABS})
    there = code, chrome, edge, desktop()

    told = await programs(*there, front=CHROME).look("fix the parser")
    assert (told.context.active_app, told.context.goal) == ("chrome", "fix the parser")
    assert told.context.browser_context is not None and told.context.editor_context is None
    assert told.context.browser_context.tab_count == 1
    assert told.named_by == {"browser": chrome.id}

    told = await programs(*there, front=CODE).look()
    assert told.context.editor_context is not None and told.context.browser_context is None
    assert told.context.editor_context.error_count == 1
    assert told.named_by == {"editor": code.id}
    assert [len(client.asked) for client in there] == [1, 1, 0, 0]


async def test_nobody_is_asked_while_something_else_is_in_front() -> None:
    code, chrome = says(editor(), {"editor_context": FILE}), says(browser(), {"browser_context": TABS})
    told = await programs(code, chrome, front=TERMINAL).look()
    assert told.context == TaskContext(active_app="other", goal="")
    assert (told.named_by, code.asked, chrome.asked) == ({}, [], [])


async def test_for_whoever_wants_to_see_all_of_it_everybody_is_asked() -> None:
    code, chrome = says(editor(), {"editor_context": FILE}), says(browser(), {"browser_context": TABS})
    context = await programs(code, chrome, front="com.cortex.daemon").everything("fix it")
    assert (context.active_app, context.goal) == ("other", "fix it")
    assert context.editor_context is not None and context.browser_context is not None


@pytest.mark.parametrize("used", [(2_000, 1_000), (1_000, 2_000)])
async def test_the_editor_window_that_was_used_last_speaks_for_the_editor(
    used: tuple[int, int],
) -> None:
    windows = [
        says(
            editor(f"window_{number}"),
            {"editor_context": {**FILE, "file_path": f"/{number}.py"}, "used_at_unix_ms": at},
        )
        for number, at in enumerate(used)
    ]
    seen = programs(*windows)
    told = await seen.look()
    latest = used.index(max(used))
    assert told.context.editor_context is not None
    assert told.context.editor_context.file_path == f"/{latest}.py"
    assert told.named_by == {"editor": f"window_{latest}"}
    assert [seen.used(window) for window in windows] == list(used)


async def test_a_window_that_has_nothing_to_say_leaves_the_word_to_the_other() -> None:
    silent = says(editor("silent"), {"used_at_unix_ms": 9_000})
    other = says(editor("other"), {"editor_context": FILE, "used_at_unix_ms": 1})
    told = await programs(other, silent).look()
    assert told.context.editor_context is not None
    assert told.named_by == {"editor": "other"}


def tabs(title: str, ago: int | None) -> dict[str, Any]:
    tab = {**TABS["all_tabs"][0], "title": title, "last_activated_ago_seconds": ago}
    return {"browser_context": {**TABS, "active_tab_title": title, "all_tabs": [tab]}}


@pytest.mark.parametrize(
    ("front", "chrome", "edge", "speaks"),
    [
        (CODE, 5, 90, "chrome"), (CODE, 90, 5, "edge"), (CODE, None, 90, "edge"),
        (EDGE, 5, 90, "edge"), (CHROME, 90, 5, "chrome"),
    ],
)  # fmt: skip
async def test_of_two_browsers_the_one_in_front_speaks_else_the_one_that_was_used_last(
    front: str, chrome: int | None, edge: int | None, speaks: str
) -> None:
    both = [
        says(browser("c", "chrome"), tabs("chrome", chrome)),
        says(browser("e", "edge"), tabs("edge", edge)),
    ]
    context = await programs(*both, front=front).everything()
    assert context.browser_context is not None
    assert context.browser_context.active_tab_title == speaks


async def test_of_two_profiles_of_the_browser_in_front_the_one_that_was_used_last_speaks() -> None:
    both = [says(browser("a"), tabs("a", 90)), says(browser("b"), tabs("b", 5))]
    for there in (both, both[::-1]):
        told = await programs(*there, front=CHROME).look()
        assert told.named_by == {"browser": "b"}


async def test_what_a_program_said_before_is_not_what_it_has_now() -> None:
    code = says(editor(), {"editor_context": FILE})
    seen = programs(code)
    await seen.look()
    code.answers.clear()
    told = await seen.look()
    assert (told.context.editor_context, told.named_by) == (None, {})


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"editor_context": {**FILE, "diagnostics": "none"}},
        {"editor_context": {"file_path": "/work/parser.py"}},
        {"editor_context": ["parser.py"]},
        {"something": "else"},
    ],
)
async def test_an_answer_nobody_can_read_is_none_and_the_other_program_still_counts(
    answer: dict[str, Any],
) -> None:
    there = says(editor(), answer), says(browser(), {"browser_context": TABS})
    context = await programs(*there).everything()
    assert context.editor_context is None
    assert context.browser_context is not None


async def test_what_a_program_said_does_not_get_into_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    await programs(says(editor(), {"editor_context": {"file_path": "/secret/plans.py"}})).look()
    assert caplog.records and "secret" not in caplog.text


async def test_a_program_that_hangs_does_not_keep_the_other_one_from_being_asked() -> None:
    asked = asyncio.Event()

    class Hangs(FakeClient):
        async def ask(self, *_: Any, **__: Any) -> Mapping[str, Any]:
            await asked.wait()
            return {}

    class Answers(FakeClient):
        async def ask(self, *_: Any, **__: Any) -> Mapping[str, Any]:
            asked.set()
            return {}

    async with asyncio.timeout(1):
        await programs(Hangs("a", "vscode"), Answers("b", "chrome")).everything()


# -- what they say by themselves --------------------------------------------


def shows(title: str) -> InFront:
    return InFront(tab=TabInfo(tab_id=7, page="a", title=title, url="https://docs.python.org"))


FILE_IN_FRONT = InFront.model_validate({"file": {"repository": "github.com/me/a", "path": "a.py"}})


async def test_a_browser_that_says_what_is_in_front_is_asked_only_after_it_has_said_something_new() -> (
    None
):
    chrome = says(browser(), {"browser_context": TABS})
    seen = programs(chrome, front=CHROME)
    seen.hear(chrome, shows("str.split"))
    first = await seen.look()
    for _ in range(10):
        assert await seen.look() == first
    assert chrome.asked == ["CONTEXT_REQUEST"]

    seen.hear(chrome, shows("str.join"))
    await seen.look()
    await seen.look()
    assert len(chrome.asked) == 2
    await seen.look(anew=True)
    assert len(chrome.asked) == 3
    await seen.everything()
    assert len(chrome.asked) == 4, "whoever wants to see all of it sees how it is now"
    seen.rest()
    await seen.look()
    assert len(chrome.asked) == 5


async def test_an_answer_that_was_on_its_way_while_the_page_changed_is_not_kept() -> None:
    chrome = browser()
    seen = programs(chrome, front=CHROME)
    seen.hear(chrome, shows("str.split"))

    def answers_late(_: Mapping[str, Any]) -> Mapping[str, Any]:
        seen.hear(chrome, shows("str.join"))
        return {"browser_context": TABS}

    chrome.answers["CONTEXT_REQUEST"] = answers_late
    await seen.look()
    await seen.look()
    assert len(chrome.asked) == 2


async def test_an_editor_is_asked_each_time_because_errors_come_and_go_in_one_file() -> None:
    code = says(editor(), {"editor_context": FILE})
    seen = programs(code)
    seen.hear(code, FILE_IN_FRONT)
    await seen.look()
    await seen.look()
    assert len(code.asked) == 2


async def test_of_several_windows_only_the_one_is_asked_that_says_it_is_in_front() -> None:
    one, other, old = (says(editor(name), {"editor_context": FILE}) for name in ("a", "b", "c"))
    there = FakeClients(one, other, old)
    seen = Programs(there, lambda: CODE, FakeClock(wall_unix_ms=5_000))
    seen.hear(one, FILE_IN_FRONT)
    seen.hear(other, InFront())
    assert (await seen.look()).named_by == {"editor": "a"}
    assert (len(one.asked), len(other.asked), len(old.asked)) == (1, 0, 0)
    assert seen.used(one) == 5_000 and seen.used(other) == 0
    there.goes(one)
    seen.gone(one)
    assert (await seen.look()).named_by == {"editor": "c"}, "nobody else says that they are"
    assert (len(one.asked), len(other.asked), len(old.asked)) == (1, 0, 1)


async def test_nobody_is_asked_for_a_window_that_is_nobodys_business() -> None:
    """Chrome is in front, and its extension says that nothing of its own is."""

    chrome = says(browser(), {"browser_context": TABS})
    seen = programs(chrome, front=CHROME)
    seen.hear(chrome, shows("str.split"))
    await seen.look()
    seen.hear(chrome, InFront())
    told = await seen.look()
    assert (told.context.browser_context, len(chrome.asked)) == (None, 1)


# -- an attempt on LeetCode -------------------------------------------------


def on(site: str, app: str = "chrome") -> TaskContext:
    page = TabInfo(tab_id=1, page="a", title="Two Sum", url=site, is_active=True)
    return TaskContext.model_validate(
        {
            "active_app": app,
            "browser_context": BrowserContext(
                active_tab_title="Two Sum", active_tab_url=site, all_tabs=[page]
            ),
        }
    )


SAID = {"problem_id": "two-sum", "wrong_answer_count": 3}


def test_an_attempt_counts_for_a_minute_while_its_page_is_in_front() -> None:
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
    attempts = Attempts(clock)
    here = on("https://leetcode.com")
    assert attempts.at(here) is None
    attempts.hear(SAID)
    attempt = attempts.at(here)
    assert attempt is not None and attempt.wrong_answer_count == 3
    clock.advance(wall_ms=60_000, monotonic_ns=60_000_000_000)
    assert attempts.at(here) is not None
    clock.advance(wall_ms=1, monotonic_ns=1_000_000)
    assert attempts.at(here) is None


def test_it_does_not_count_after_a_night() -> None:
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
    attempts = Attempts(clock)
    attempts.hear(SAID)
    clock.sleep(8 * 3_600_000)
    assert attempts.at(on("https://leetcode.com")) is None


@pytest.mark.parametrize(
    "elsewhere",
    [
        on("https://docs.python.org"),
        on("https://leetcode.com.example.org"),
        on("https://leetcode.com", app="vscode"),
        TaskContext(active_app="chrome", editor_context=None, browser_context=None, goal=""),
    ],
)
def test_it_does_not_count_while_something_else_is_in_front(elsewhere: TaskContext) -> None:
    attempts = Attempts(FakeClock(mono_ns=10**12))
    attempts.hear(SAID)
    assert attempts.at(elsewhere) is None


def test_a_page_nobody_can_read_leaves_the_attempt_as_it_was() -> None:
    attempts = Attempts(FakeClock(mono_ns=10**12))
    attempts.hear(SAID)
    attempts.hear({"wrong_answer_count": -1})
    attempts.hear(None)
    attempt = attempts.at(on("https://leetcode.cn"))
    assert attempt is not None and attempt.problem_id == "two-sum"


# -- as text ----------------------------------------------------------------


def test_the_context_as_text_names_what_is_there_and_numbers_the_tabs() -> None:
    context = TaskContext(
        active_app="vscode",
        goal="fix the parser",
        editor_context=EditorContext(
            file_path="parser.py",
            visible_range=(1, 50),
            symbol_at_cursor="read_header",
            diagnostics=[
                Diagnostic.model_validate({"severity": "error", "message": "bad", "line": 88}),
                Diagnostic.model_validate({"severity": "hint", "message": "unused", "line": 2}),
            ],
            visible_code="def read_header(): ...",
        ),
        browser_context=BrowserContext(
            active_tab_title="str.split",
            active_tab_url="",
            all_tabs=[
                TabInfo(title="str.split", url="https://docs.python.org", is_active=True),
                TabInfo(title="Rain", url="https://www.youtube.com", tab_type="video"),
            ],
        ),
    )
    text = context.to_llm_context()
    assert text.splitlines() == [
        "In front: the editor",
        "Goal: fix the parser",
        "File: parser.py",
        "At: read_header",
        "Error in line 88: bad",
        "Code in sight:",
        "def read_header(): ...",
        "Tab 0 [other, in front]: str.split, https://docs.python.org",
        "Tab 1 [video]: Rain, https://www.youtube.com",
    ]
