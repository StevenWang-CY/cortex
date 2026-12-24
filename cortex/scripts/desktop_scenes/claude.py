"""Claude, from the first look to the limit, and a request at every moment of its life."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any

from PySide6.QtWidgets import QWidget

from cortex.application.clock import SYSTEM_CLOCK
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.what_goes import KINDS
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.config.settings import LLMConfig, ProviderId
from cortex.libs.llm.models import MODELS
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.context import Diagnostic, EditorContext, TaskContext
from cortex.libs.schemas.privacy import ContextPreviewResponse, ContextSourceSelection
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.services.llm_engine.cleaning import Cleaned, clean
from cortex.services.llm_engine.context_broker import provider_retention_disclosure
from cortex.services.llm_engine.facts import Facts

PHRASE = "SEND PREVIEWED CONTEXT ONCE"
CHOSEN = ("noticed", "user_goal", "editor_metadata", "editor_content", "browser_metadata")
NOTICED = Facts(
    "The same error for eight minutes.",
    'parser.py, line 88: "group" is not a known attribute of "None".',
    ("It appeared nine minutes ago, while you were working on parser.py.",),
)
AT_WORK = TaskContext(
    active_app="vscode", goal="finish the failing parser test",
    editor_context=EditorContext(
        file_path="/somewhere/parser.py", visible_range=(80, 92), symbol_at_cursor="parse_header",
        diagnostics=[Diagnostic(
            severity="error", message='"group" is not a known attribute of "None"', line=88
        )],
        visible_code=(
            "def parse_header(line: str) -> tuple[str, str]:\n"
            "    found = HEADER.match(line)\n"
            f"    # token = {'x1y2' * 4}\n"
            "    return found.group(1), found.group(2)"
        ),
    ),
)


def _made_of(kinds: tuple[str, ...]) -> tuple[ContextSourceSelection, Cleaned]:
    chosen = ContextSourceSelection.model_validate({kind.id: kind.id in kinds for kind in KINDS})
    return chosen, clean(AT_WORK, chosen, facts=NOTICED)


WORDS = _made_of(CHOSEN)[1].outbound.words
"""As Cortex puts them together."""


class NoKeys:
    """It takes everything, and has nothing, or the keys of these from before."""

    def __init__(self, *there: str) -> None:
        self._there: set[str] = set(there)

    def there(self, provider: Provider) -> bool:
        return provider.id in self._there

    def keep(self, provider: Provider, key: str) -> bool:
        self._there.add(provider.id)
        return True

    def forget(self, provider: Provider) -> bool:
        self._there.discard(provider.id)
        return True


def preview(
    words: str = "", *, seconds: float = 600, name: str = "a", kinds: tuple[str, ...] = CHOSEN,
    through: ProviderId = "direct",
) -> dict[str, Any]:
    """What Cortex sends when it has prepared a request, put together as Cortex does it."""

    chosen, made = _made_of(kinds)
    words = words or made.outbound.words
    config = LLMConfig(provider=through)
    return ContextPreviewResponse.from_clock(
        SYSTEM_CLOCK, preview_id=f"ctx_{name * 40}", request_digest="0" * 64,
        expires_at_unix_ms=SYSTEM_CLOCK.unix_ms() + round(1000 * seconds),
        provider=through, model=MODELS[config.model_default].name,
        retention=provider_retention_disclosure(config), selection=chosen,
        outbound_context=made.outbound.context, outbound_user_prompt=words,
        field_disclosures=list(made.disclosures), redaction_count=made.redaction_count,
        outbound_utf8_bytes=len(words.encode()),
    ).model_dump(mode="json")


def answer(headline: str = "", summary: str = "", label: str = "") -> dict[str, Any]:
    """What Cortex sends when Claude has written something."""

    label = label or "re.match in the Python docs"
    return {
        "preview_id": f"ctx_{'a' * 40}", "sent": True,
        "plan": {
            "level": "overlay_only", "headline": headline or "HEADER did not match this line.",
            "situation_summary": summary or (
                "re.match returns None when nothing matches, so look at found before you ask it for a"
                " group."
            ),
            "primary_focus": label, "micro_steps": [{"text": label}], "ui_plan": {},
            "suggested_actions": [{
                "action_type": "open_url", "label": label,
                "target": "https://docs.python.org/3/library/re.html#re.match",
            }],
        },
    }


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], ClaudePage]] = {
        "off": lambda: claude_page(claude=False),
        "no key": lambda: claude_page(ready=False),
        "a key was pasted": _pasted,
        "not a key": _refused,
        "ready": lambda: claude_page(ready=True, there=True, spent=0.42),
        "the key, to be removed": lambda: _removing(claude_page(ready=True, there=True, spent=0.42)),
        "a key that cannot be read": lambda: claude_page(ready=False, there=True),
        "a Keychain that is locked": lambda: claude_page(ready=False, why_not="keychain_silent"),
        "a key that works": lambda: claude_page(ready=True, there=True, spent=0, key="works"),
        "a key that nobody takes": lambda: claude_page(ready=True, there=True, spent=0, key="refused"),
        "at the limit": lambda: claude_page(ready=True, there=True, spent=1.52, fits=False),
        "near the limit": lambda: claude_page(ready=True, there=True, spent=1.44, fits=False),
        "no limit": lambda: claude_page(ready=True, there=True, spent=0.003, limit=None),
        "through Amazon": lambda: claude_page(ready=False, through="bedrock"),
        "through Google": lambda: claude_page(ready=False, through="vertex"),
        "through Google, without a project": lambda: claude_page(
            ready=False, through="vertex", why_not="project_missing"
        ),
        "not running, with a key": _not_running,
        "nobody answers, with a key": lambda: _silent(claude_page(there=True)),
        "nobody answers, through Google": lambda: _silent(claude_page(through="vertex")),
        "nothing chosen": lambda: asked(),
        "some chosen": lambda: _choosing(CHOSEN),
        "it cannot be prepared": _cannot,
        "a request": lambda: reading(),
        "a request through Amazon": lambda: reading(through="bedrock"),
        "a request, a minute is left": lambda: reading(seconds=60),
        "a request in Chinese": lambda: reading(WORDS.replace("finish the failing parser test", CHINESE)),
        "a long request": lambda: reading(
            WORDS + "\n" + "\n".join(f"    x_{n} = compute({n})" for n in range(200))
        ),
        "a request, its time is over": lambda: reading(seconds=-1),
        "a request, the same anew": lambda: _anew(WORDS),
        "a request anew, with other words": lambda: _anew(
            WORDS.replace("eight minutes", "eleven minutes").replace("line 88", "line 91")
            .replace("In: parse_header\n", "")
        ),
        "a request on its way": lambda: sent(),
        "it has answered": lambda: _answered(),
        "it has answered at length": lambda: _answered(LONG[:100], f"{LONG}. {LONG}.", LONG),
        "it has answered in Chinese": lambda: _answered(CHINESE, f"{CHINESE}。" * 4, CHINESE * 3),
        "a request that did not go": lambda: _failed("no_connection"),
        "a request came to nothing": lambda: _failed("invalid_response"),
        "nobody can tell if it went": lambda: _failed("out_of_time"),
    }
    drawn_by_qt = ("a key was pasted", "not a key")
    for name, make in ways.items():
        foreign = name in drawn_by_qt or "Chinese" in name
        yield Scene(f"Claude, {name}", partial(_page, make), view=True, foreign=foreign)


def claude_page(
    *, claude: bool = True, there: bool = False, ready: bool | None = None,
    spent: float | None = None, fits: bool = True, limit: float | None = 1.5,
    through: ProviderId = "direct", chosen: tuple[str, ...] = (), why_not: str = "credentials_missing",
    key: str = "",
) -> ClaudePage:
    """The page, and a Cortex that always says the same."""

    store = Store()
    store.hear({"settings": {"claude": claude, "claude_through": through, "dollars_a_day": limit}})
    page = ClaudePage(
        store, NoKeys(*([through] if there else [])), {"may_go_to_claude": json.dumps(chosen)},
        errands=AtOnce(),
    )
    if ready is not None:
        page.readiness_wanted.connect(
            lambda way: page.apply_readiness(way, ready, "" if ready else why_not, key)
        )
    if spent is not None:
        page.cost_wanted.connect(lambda: page.apply_spent(spent, limit, fits))
    page._look()
    return page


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
    page._store.lose()
    return page


def _silent(page: ClaudePage) -> ClaudePage:
    page.readiness_wanted.connect(lambda _: page._nobody_answers())
    page._look()
    return page


# -- a request --------------------------------------------------------------


def asked(chosen: tuple[str, ...] = (), through: ProviderId = "direct") -> ClaudePage:
    """Somebody has pressed "Look at one"."""

    page = claude_page(ready=True, there=True, spent=0.42, chosen=chosen, through=through)
    page.look_at.click()
    return page


def _choosing(chosen: tuple[str, ...]) -> ClaudePage:
    page = reading(chosen=chosen)
    page.request.acts.back.click()
    return page


def reading(
    words: str = "", *, seconds: float = 600, chosen: tuple[str, ...] = CHOSEN,
    through: ProviderId = "direct",
) -> ClaudePage:
    page = asked(chosen, through)
    page.apply_preview(preview(words, seconds=seconds, kinds=chosen, through=through))
    return page


def _cannot() -> ClaudePage:
    page = asked(CHOSEN)
    page.apply_error({"operation": "preview", "message": "Cortex is paused"})
    return page


def _anew(words: str) -> ClaudePage:
    page = reading(seconds=-1)
    page.request.acts.show_it.click()
    page.apply_preview(preview(words, name="b"))
    return page


def sent() -> ClaudePage:
    """And has read it, and sent it."""

    page = reading()
    page.request.asking._came -= page.request.asking.UNREAD_MS
    page.request.acts.send.click()
    return page


def _answered(*words: str) -> ClaudePage:
    page = sent()
    page.apply_confirmation(answer(*words))
    return page


def _failed(reason: str) -> ClaudePage:
    page = sent()
    page.apply_error({"operation": "confirm", "message": reason})
    return page


def _page(make: Callable[[], ClaudePage]) -> QWidget:
    window = AppWindow("Gallery", (660, 640))
    Column(window).put(make(), takes_the_rest=True)
    return window
