"""The states of a request to Claude, and of the list of what went, for ``contracts/views.json``.

The words that would go are put together from what is on a screen, by the same functions that the
daemon uses. Only the screen is made up.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig, ProviderId
from cortex.libs.llm.models import MODELS
from cortex.libs.ports.spending import Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Question, Went
from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, SuggestedAction, UIPlan
from cortex.libs.schemas.privacy import ContextPreviewResponse, ContextSourceSelection
from cortex.libs.schemas.views import RequestView, WentView
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.context_broker import provider_retention_disclosure
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.plan_draft import in_words
from cortex.services.presentation.request import KINDS, Request, tell_request, tell_went, withheld
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar

CHINESE: Final = "把分布式系统那一章写完"
CHOSEN: Final = ("noticed", "user_goal", "editor_metadata", "editor_content", "browser_metadata")
NOTICED: Final = Facts(
    "The same error for eight minutes.",
    'parser.py, line 88: "group" is not a known attribute of "None".',
    ("It appeared nine minutes ago, while you were working on parser.py.",),
    "same error",
)
CODE: Final = """\
def parse_header(line: str) -> tuple[str, str]:
    found = HEADER.match(line)
    return found.group(1), found.group(2)"""
A_SECRET: Final = f"token = \"{'x1y2' * 6}\"\n"
AT_WORK: Final = TaskContext(
    active_app="vscode", goal="finish the failing parser test",
    editor_context=EditorContext(
        file_path="/somewhere/parser.py", visible_range=(80, 92), symbol_at_cursor="parse_header",
        diagnostics=[Diagnostic(
            severity="error", message='"group" is not a known attribute of "None"', line=88
        )],
        visible_code=CODE,
    ),
    browser_context=BrowserContext(
        active_tab_title="Rain", active_tab_url="https://www.youtube.com",
        all_tabs=[
            TabInfo(
                tab_id=1, page="a" * 16, title="re, regular expression operations",
                url="https://docs.python.org", tab_type="documentation",
            ),
            TabInfo(tab_id=2, page="b" * 16, title="Rain", url="https://www.youtube.com", tab_type="video"),
        ],
    ),
)  # fmt: skip
PLAN: Final = InterventionPlan(
    level="overlay_only", headline="HEADER did not match this line.",
    situation_summary="re.match returns None when nothing matches, so look at found before you ask"
    " it for a group.",
    primary_focus="re.match", micro_steps=[MicroStep.model_validate({"text": "re.match"})],
    ui_plan=UIPlan.model_validate({}),
    suggested_actions=[SuggestedAction(
        action_type="open_url", label="re.match in the Python docs",
        target="https://docs.python.org/3/library/re.html",
    )],
)  # fmt: skip


def prepared(
    now: int, *, seconds: float = 600, kinds: tuple[str, ...] = CHOSEN, through: ProviderId = "direct",
    goal: str = "", code: str = CODE,
) -> ContextPreviewResponse:  # fmt: skip
    """A request as the daemon makes it. It can be sent for so many seconds more."""

    chosen = ContextSourceSelection.model_validate({kind.id: kind.id in kinds for kind in KINDS})
    work = AT_WORK.model_copy(deep=True)
    assert work.editor_context is not None
    work.goal, work.editor_context.visible_code = goal or work.goal, code
    made, config = clean(work, chosen, facts=NOTICED), LLMConfig(provider=through)
    words = made.outbound.words
    return ContextPreviewResponse.from_clock(
        FakeClock(wall_unix_ms=now), preview_id=f"ctx_{'a' * 40}", request_digest="0" * 64,
        expires_at_unix_ms=now + round(1000 * seconds), provider=through,
        model=MODELS[config.model_default].name, retention=provider_retention_disclosure(config),
        selection=chosen, outbound_context=made.outbound.context, outbound_user_prompt=words,
        field_disclosures=list(made.disclosures), redaction_count=made.redaction_count,
        outbound_utf8_bytes=len(words.encode()), costs_at_most_usd=0.0491,
    )  # fmt: skip


def requests(now: int) -> dict[str, RequestView]:
    shown = Request("shown", f"ctx_{'a' * 43}", "int_1", seen=prepared(now))
    of_their_own = replace(shown, about="")
    failed = replace(shown, stands="failed")
    example = replace(of_their_own, example=True)
    with_a_secret = prepared(now, code=A_SECRET + CODE)
    again = prepared(now).model_copy(update={"same_words_as_before": True})
    long = prepared(now, code="\n".join(f"    x_{n} = compute({n})" for n in range(200)))
    states = {
        "being prepared": Request("preparing", shown.name, "int_1"),
        "shown": shown,
        "shown once more": replace(shown, seen=again),
        "a minute is left": replace(shown, seen=prepared(now, seconds=30)),
        "seconds are left": replace(shown, seen=prepared(now, seconds=6)),
        "too late": replace(shown, seen=prepared(now, seconds=-1)),
        "with a secret in it": replace(shown, seen=with_a_secret),
        "no money left": replace(shown, room=Verdict(False, "enough")),
        "the other Macs are out of reach": replace(shown, room=Verdict(False, "out of touch")),
        "through Amazon": replace(shown, seen=prepared(now, through="bedrock")),
        "long": replace(shown, seen=long),
        "in Chinese": replace(shown, seen=prepared(now, goal=CHINESE)),
        "on its way": replace(shown, stands="sending"),
        "answered": replace(of_their_own, stands="answered", plan=PLAN),
        "answered too late for the card": replace(shown, stands="answered", plan=PLAN),
        "it did not go": replace(failed, why="no_connection", went=False),
        "it went for nothing": replace(failed, why="auth_error", went=True),
        "nobody can tell if it went": replace(failed, why="failed"),
        "nothing to read": Request("nothing", shown.name, "int_1", why="paused"),
        "an example": example,
        "an example with a secret in it": replace(example, seen=with_a_secret),
        "an example, too late": replace(example, seen=prepared(now, seconds=-1)),
        "put away": Request("gone", shown.name, "int_1"),
    }
    told = {name: tell_request(state, now, rev=1) for name, state in states.items()}
    return {**told, "others look on": tell_request(shown, now, rev=1, watched=True)}


def went(now: int, calendar: Calendar) -> dict[str, WentView]:
    words, receiver = prepared(now).outbound_user_prompt, "Anthropic"

    def row(ago: int, came: str, *, rule: str = "same error", answer: str = "") -> Went:
        question = Question(rule, receiver, "Claude Sonnet 5.6", words, read=not rule)
        return Went(f"{ago}", now - ago, question, came, answer, micros=5_400)

    answered = row(4 * MINUTE_MS, ANSWERED, answer=in_words(PLAN))
    week = [
        answered,
        row(2 * HOUR_MS, "no_step", rule="hard problem", answer='{"step": {"kind": "nothing"}}'),
        replace(row(20 * HOUR_MS, UNKNOWN, rule="scattered"), micros=49_100, at_most=True),
        row(26 * HOUR_MS, LATE, rule="adrift"),
        replace(row(50 * HOUR_MS, ANSWERED, rule="", answer=in_words(PLAN)), micros=12_800),
        replace(row(75 * HOUR_MS, "broken_off"), micros=49_100, at_most=True),
        replace(row(76 * HOUR_MS, "auth_error"), micros=0),
    ]
    return {
        "nothing went": tell_went((), now, calendar), "one": tell_went([answered], now, calendar),
        "a week": tell_went(week, now, calendar), "others look on": withheld(),
    }  # fmt: skip


__all__ = ["AT_WORK", "CHOSEN", "NOTICED", "PLAN", "prepared", "requests", "went"]
