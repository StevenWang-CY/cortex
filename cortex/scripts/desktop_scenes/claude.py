"""Claude, from the first look to what went to it, and a request at every moment of its life.

What stands there about a request, about what went and in the first line is composed by the daemon:
these are its documents, out of ``contracts/views.json``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC
from functools import partial
from typing import cast

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.keychain import Kept
from cortex.apps.desktop_shell.views.claude.window import RequestWindow
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.config.settings import LLMConfig, ProviderId
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.views import ClaudeView, RequestView, WentView
from cortex.scripts.desktop_scenes import STOPPED, Scene, documents
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import Over, tell_ahead, why_over
from cortex.services.presentation.words import HOUR_MS, Calendar

NOW = 1_797_949_680_000
_AHEAD = (
    "it goes ahead", "the key is not taken for days", "no answer the last time",
    "no answer since yesterday",
)  # fmt: skip
"""How it stands for somebody who has said "Go ahead"."""


class NoKeys:
    """It takes everything, and has nothing, or the keys of these from before."""

    def __init__(self, *there: str) -> None:
        self._there: set[str] = set(there)

    def there(self, provider: Provider) -> bool:
        return provider.id in self._there

    def keep(self, provider: Provider, key: str) -> Kept:
        self._there.add(provider.id)
        return "kept"

    def forget(self, provider: Provider) -> bool:
        self._there.discard(provider.id)
        return True


def request(state: str) -> RequestView:
    """One of the documents, as it comes to the window or to the page."""

    return RequestView.model_validate(documents("request")[state])


def went(state: str) -> WentView:
    return WentView.model_validate(documents("went")[state])


def stands(state: str) -> ClaudeView:
    return ClaudeView.model_validate(documents("claude")[state])


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], ClaudePage]] = {
        "off": lambda: claude_page("", claude=False),
        "off, and something went before": lambda: claude_page("", claude=False, what_went="one"),
        "a key was pasted": _pasted,
        "not a key": _not_a_key,
        "the key, to be removed": _removing,
        "it goes ahead, with the code": lambda: claude_page(
            "it goes ahead", ahead=True, code=True, what_went="a week"
        ),
        "it goes ahead no longer": lambda: claude_page(
            over=Over("another_receiver", "Amazon Bedrock, in the United States", 0, "Anthropic", 30)
        ),
        "an example came too late": _too_late,
        "not running, with a key": _not_running,
        "nobody answers": _silent,
        "an example is wanted": _wanted,
        **{
            f"a list, {state}": partial(_reading_what_went, state)
            for state in documents("went") if went(state).rows
        },
        "a list, read": lambda: _reading_what_went("a week", lambda page: page.went.rows[0].open.click()),
        "a list, forgotten": lambda: _reading_what_went("one", lambda page: page.went.wanted.emit(True)),
    }  # fmt: skip
    for state in documents("claude"):
        ways[state] = partial(claude_page, state)
    drawn_by_qt = ("a key was pasted", "not a key")
    for name, make in ways.items():
        yield Scene(f"Claude, {name}", partial(_page, make), view=True, foreign=name in drawn_by_qt)
    for state in documents("request"):
        view = request(state)
        if view.phase == "gone":
            continue
        build: Callable[[], QWidget] = partial(request_window, state)
        if not view.about:
            build = partial(_page, partial(reading, state))
        yield Scene(f"A request, {state}", build, view=True, foreign="Chinese" in state)


def claude_page(
    state: str = "asked when it is wanted", *, claude: bool = True, ahead: bool | None = None,
    code: bool = False, over: Over | None = None, what_went: str = "nothing went",
    key: bool | None = None,
) -> ClaudePage:  # fmt: skip
    """The page, and a Cortex that always says the same."""

    view = stands(state) if state else None
    through = cast(ProviderId, view.through if view is not None else "direct")
    ahead = state in _AHEAD if ahead is None else ahead
    standing = given(LLMConfig(provider=through), code=code, at=NOW - HOUR_MS) if ahead else None
    store = Store()
    store.hear({
        "settings": {
            "claude": claude, "claude_through": through, "claude_code": code,
            "dollars_a_day": None if state == "without a limit" else 1.5,
            "claude_ahead": standing.model_dump(mode="json") if standing is not None else None,
        },
        "notes": {} if standing is None else {
            "claude_ahead": tell_ahead(standing, NOW, Calendar(UTC))
        },
        "troubles": {} if over is None else {"claude_ahead": why_over(over)},
    })  # fmt: skip
    there = view is not None and state != "no key" and through != "vertex" if key is None else key
    page = ClaudePage(store, NoKeys(*([through] if there else [])), errands=AtOnce())
    kept = [went(what_went)]

    def answer(forget: bool) -> None:
        if forget:
            kept[0] = went("nothing went")
        page.apply_went(kept[0])

    page.went_wanted.connect(answer)
    if view is not None:
        page.look_wanted.connect(lambda: page.apply(view))
    page._look()
    return page


def _pasted() -> ClaudePage:
    page = claude_page("no key")
    page.key.field.line.line.setText("sk-ant-api03-" + "x" * 95)
    return page


def _not_a_key() -> ClaudePage:
    page = _pasted()
    page.key.field.line.line.setText("ABSK" + "x" * 128)
    page.key.field.keep()
    return page


def _removing() -> ClaudePage:
    page = claude_page()
    page.key.remove.open()
    return page


def _not_running() -> ClaudePage:
    page = claude_page()
    page._store.lose(STOPPED)
    return page


def _silent() -> ClaudePage:
    page = claude_page("", key=True)
    page.look_wanted.connect(page._nobody_answers)
    page._look()
    return page


def _too_late() -> ClaudePage:
    page = claude_page()
    page._store.hear({
        "settings": {"claude": True},
        "refused": {"claude_ahead": "The example was no longer there. Read another one"},
    })  # fmt: skip
    return page


def _reading_what_went(state: str, then: Callable[[ClaudePage], object] = lambda _: None) -> ClaudePage:
    page = claude_page(what_went=state)
    page.what_goes.read.click()
    then(page)
    return page


# -- a request --------------------------------------------------------------


def _wanted() -> ClaudePage:
    page = claude_page()
    page.what_goes.example.click()
    return page


def reading(state: str) -> ClaudePage:
    """Somebody has pressed "Read an example"."""

    page = claude_page(code="code" in state or "made up" in state or "secret" in state)
    page.what_goes.example.click()
    page.apply_request(request(state))
    return page


def request_window(state: str) -> RequestWindow:
    """Somebody has pressed "Ask Claude" on the card."""

    view, store = request(state), Store()
    code = state not in ("without the code", "about a problem", "being prepared", "nothing to read")
    store.hear({"settings": {"claude": True, "claude_code": code}})
    window = RequestWindow(store)
    window.request.asking.about = view.about
    window.request.apply(view)
    return window


def _page(make: Callable[[], ClaudePage]) -> QWidget:
    window = AppWindow("Gallery", (660, 640))
    Column(window).put(make(), takes_the_rest=True)
    return window
