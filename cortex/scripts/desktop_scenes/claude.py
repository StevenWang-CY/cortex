"""Claude, from the first look to the limit, and a request at every moment of its life.

What stands on the pages about a request and about what went is composed by the daemon: these are
its documents, out of ``contracts/views.json``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from datetime import UTC
from functools import partial
from typing import Any

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.keychain import Kept
from cortex.apps.desktop_shell.views.claude.window import RequestWindow
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.config.settings import ProviderId
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.views import RequestView, WentView
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED, Scene, documents
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.scripts.request_contracts import CHOSEN, prepared
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import tell_ahead, why_over
from cortex.services.presentation.words import HOUR_MS, Calendar

KINDS = dict.fromkeys(CHOSEN, True)
"""What somebody has let go along the last time."""
NOW = 1_797_949_680_000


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


def request(state: str, **changed: Any) -> RequestView:
    """One of the documents, as it comes to the card's own window."""

    return RequestView.model_validate({**documents("request")[state], **changed})


def of_their_own(state: str, **changed: Any) -> RequestView:
    """The same for somebody who asks in Settings, of themselves."""

    return request(state, about="", **changed)


def went(state: str) -> WentView:
    return WentView.model_validate(documents("went")[state])


def answered(headline: str, summary: str, step: str) -> dict[str, Any]:
    """Other words of Claude's."""

    reply = documents("request")["answered"]["reply"]
    return {"reply": {**reply, "headline": headline, "summary": summary, "step": step}}


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], ClaudePage]] = {
        "off": lambda: claude_page(claude=False),
        "off, and something went before": lambda: claude_page(claude=False, what_went="one"),
        "no key": lambda: claude_page(ready=False),
        "a key was pasted": _pasted,
        "not a key": _refused,
        "ready": lambda: ready(),
        "the key, to be removed": lambda: _removing(ready()),
        "a key that cannot be read": lambda: claude_page(ready=False, there=True),
        "a Keychain that is locked": lambda: claude_page(ready=False, why_not="keychain_silent"),
        "a key that works": lambda: ready(spent=0, key="works"),
        "a key that nobody takes": lambda: ready(spent=0, key="refused"),
        "a key that Amazon does not take": lambda: ready(spent=0, key="refused", through="bedrock"),
        "an account at its limit": lambda: ready(key="account_limit", ahead=True, what_went="one"),
        "at the limit": lambda: ready(spent=1.52, fits=False),
        "near the limit": lambda: ready(spent=1.44, fits=False),
        "no limit": lambda: ready(spent=0.003, limit=None),
        "through Amazon": lambda: claude_page(ready=False, through="bedrock"),
        "through Google": lambda: claude_page(ready=False, through="vertex"),
        "through Google, without a project": lambda: claude_page(
            ready=False, through="vertex", why_not="project_missing"
        ),
        "not running, with a key": _not_running,
        "nobody answers, with a key": lambda: _silent(claude_page(there=True)),
        "nobody answers, through Google": lambda: _silent(claude_page(through="vertex")),
        "it goes ahead": lambda: ready(ahead=True, what_went="a week"),
        "it goes ahead no longer": lambda: ready(
            over=why_over("another_receiver", "Anthropic", "Amazon Bedrock, anywhere in the world")
        ),
        "an example came too late": _example_refused,
        "a week of what went": lambda: _reading_what_went(ready(what_went="a week")),
        "what went, while others look on": lambda: ready(what_went="others look on"),
        "an example is wanted": lambda: _wanted(example=True),
        "an example": lambda: reading(of_their_own("an example"), example=True),
        "an example with a secret in it": lambda: reading(
            of_their_own("an example with a secret in it"), example=True
        ),
        "an example, too late": lambda: reading(of_their_own("an example, too late"), example=True),
        "a request of their own": lambda: reading(of_their_own("shown")),
        "a request, to be changed": lambda: _changing(reading(of_their_own("shown"))),
        "a request, something new in it": _anew,
        "a request, answered": lambda: reading(of_their_own("answered")),
        "answered at length": lambda: reading(
            of_their_own("answered", **answered(LONG[:100], f"{LONG}. {LONG}.", LONG))
        ),
        "answered in Chinese": lambda: reading(
            of_their_own("answered", **answered(CHINESE, f"{CHINESE}。" * 4, CHINESE * 3))
        ),
    }  # fmt: skip
    drawn_by_qt = ("a key was pasted", "not a key")
    for name, make in ways.items():
        foreign = name in drawn_by_qt or "Chinese" in name
        yield Scene(f"Claude, {name}", partial(_page, make), view=True, foreign=foreign)
    for state, view in documents("request").items():
        if view["about"] and view["phase"] != "gone":
            yield Scene(
                f"A request, {state}", partial(request_window, state), view=True,
                foreign="Chinese" in state,
            )  # fmt: skip


def claude_page(
    *, claude: bool = True, there: bool = False, ready: bool | None = None,
    spent: float | None = None, fits: bool = True, limit: float | None = 1.5,
    through: ProviderId = "direct", kinds: Mapping[str, bool] = KINDS,
    why_not: str = "credentials_missing", key: str = "", ahead: bool = False, over: str = "",
    what_went: str = "nothing went",
) -> ClaudePage:  # fmt: skip
    """The page, and a Cortex that always says the same."""

    store = Store()
    standing = given(prepared(NOW), at=NOW - HOUR_MS) if ahead else None
    store.hear({
        "settings": {
            "claude": claude, "claude_through": through, "dollars_a_day": limit,
            "claude_kinds": dict(kinds),
            "claude_ahead": standing.model_dump(mode="json") if standing is not None else None,
        },
        "notes": {} if standing is None else {
            "claude_ahead": tell_ahead(standing, NOW, Calendar(UTC))
        },
        "troubles": {"claude_ahead": over} if over else {},
    })  # fmt: skip
    page = ClaudePage(store, NoKeys(*([through] if there else [])), errands=AtOnce())
    page.went_wanted.connect(lambda _: page.apply_went(went(what_went)))
    if ready is not None:
        page.readiness_wanted.connect(
            lambda way: page.apply_readiness(way, ready, "" if ready else why_not, key)
        )
    if spent is not None:
        page.cost_wanted.connect(lambda: page.apply_spent(spent, limit, fits))
    page._look()
    return page


def ready(*, spent: float = 0.42, **others: Any) -> ClaudePage:
    """Claude can be asked."""

    return claude_page(ready=True, there=True, spent=spent, **others)


def _pasted() -> ClaudePage:
    page = claude_page(ready=False)
    page.key.field.line.line.setText("sk-ant-api03-" + "x" * 95)
    return page


def _refused() -> ClaudePage:
    page = _pasted()
    page.key.field.line.line.setText("ABSK" + "x" * 128)
    page.key.field.keep()
    return page


def _removing(page: ClaudePage) -> ClaudePage:
    page.key.remove.open()
    return page


def _not_running() -> ClaudePage:
    page = claude_page(there=True)
    page._store.lose(STOPPED)
    return page


def _silent(page: ClaudePage) -> ClaudePage:
    page.readiness_wanted.connect(lambda _: page._nobody_answers())
    page._look()
    return page


def _example_refused() -> ClaudePage:
    page = ready()
    page._store.hear({
        "settings": {"claude": True, "claude_kinds": KINDS},
        "refused": {"claude_ahead": "Its time was over. Read an example once more."},
    })  # fmt: skip
    return page


def _reading_what_went(page: ClaudePage) -> ClaudePage:
    page.went.rows[0].open.click()
    return page


# -- a request --------------------------------------------------------------


def _wanted(*, example: bool, **others: Any) -> ClaudePage:
    """Somebody has pressed "Look at one", or "Read an example"."""

    page = ready(**others)
    (page.ways.example if example else page.look_at).click()
    return page


def reading(view: RequestView, *, example: bool = False, **others: Any) -> ClaudePage:
    page = _wanted(example=example, **others)
    page.apply_request(view)
    return page


def _changing(page: ClaudePage) -> ClaudePage:
    page.request.reading.along.change.click()
    return page


def _anew() -> ClaudePage:
    """They have let one kind more go along, and see what that has brought."""

    whole = of_their_own("shown", rev=2, id=f"ctx_{'b' * 40}")
    less = whole.words.partition("</NOTICED>\n")[2]
    page = _changing(reading(of_their_own("shown", words=less), kinds={**KINDS, "noticed": False}))
    page.request.reading.along.switches["noticed"].click()
    page.apply_request(whole)
    return page


def request_window(state: str) -> RequestWindow:
    """Somebody has pressed "Ask Claude" on the card."""

    store = Store()
    store.hear({"settings": {"claude": True, "claude_kinds": KINDS}})
    window = RequestWindow(store)
    window.hear(request("being prepared", id=request(state).id))
    window.hear(request(state, rev=2))
    return window


def _page(make: Callable[[], ClaudePage]) -> QWidget:
    window = AppWindow("Gallery", (660, 640))
    Column(window).put(make(), takes_the_rest=True)
    return window
