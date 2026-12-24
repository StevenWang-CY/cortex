"""Claude in every state, for ``contracts/views.json``: a request, the list of what went, and the first
line in Settings.

The words that would go are put together from what is on a screen, by the same functions that the
daemon uses. Only the screen is made up.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Final

from cortex.libs.config.settings import LLMConfig, ProviderId
from cortex.libs.llm.providers import route
from cortex.libs.ports.spending import Spent, Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Question, Went
from cortex.libs.schemas.context import Diagnostic, EditorContext
from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, UIPlan
from cortex.libs.schemas.views import ClaudeView, RequestView, WentView
from cortex.services.llm_engine.cleaning import clean, example
from cortex.services.llm_engine.client import KEYCHAIN_SILENT, NO_KEY, NO_PROJECT, READY
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.last_word import WORKS, LastWord
from cortex.services.llm_engine.plan_draft import in_words
from cortex.services.presentation.claude import How, tell_claude
from cortex.services.presentation.request import (
    Fate,
    Request,
    Seen,
    tell_request,
    tell_went,
    withheld,
)
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.services.steps import open_page

PARSER: Final = "/somewhere/parser.py"
ERROR: Final = Facts(
    "The same error for eight minutes.",
    'parser.py, line 88 (Pylance, reportOptionalMemberAccess): "group" is not a known attribute of'
    ' "None"',
    "open re.match in the Python docs, docs.python.org",
    "same error",
    ("The error came up at 15:19 in parser.py, and has been there since.",),
    PARSER, 88,
)  # fmt: skip
PROBLEM: Final = Facts(
    "Three failed attempts at Koko Eating Bananas.",
    "Koko Eating Bananas, on LeetCode, filed under Binary Search. The last submission was judged “Wrong"
    " Answer”.",
    "open Binary search, cp-algorithms.com", "hard problem",
)  # fmt: skip
CODE: Final = """\
def parse_header(line: str) -> tuple[str, str]:
    found = HEADER.match(line)
    # A header is a name and a value.
    return found.group(1), found.group(2)"""
IN_CHINESE: Final = CODE.replace("A header is a name and a value.", "每一行开头是名称，后面是对应的值。")
A_SECRET: Final = f'token = "{"x1y2" * 6}"\n{CODE}'
LONG: Final = "\n".join(f"    x_{n} = compute({n})" for n in range(200))
PLAN: Final = InterventionPlan(
    level="overlay_only", headline="HEADER did not match this line.",
    situation_summary="re.match returns None when nothing matches, so look at found before you ask"
    " it for a group.",
    primary_focus="re.match", micro_steps=[MicroStep.model_validate({"text": "re.match"})],
    ui_plan=UIPlan.model_validate({}),
    suggested_actions=[
        open_page("https://docs.python.org/3/library/re.html", "re.match in the Python docs")
    ],
)


def editor(code: str = CODE) -> EditorContext:
    """What somebody has in front of them, with the error in the last line of it, if that is not so
    long."""

    first = max(1, ERROR.line - code.count("\n"))
    return EditorContext(
        file_path=PARSER, visible_range=(first, first + code.count("\n")),
        symbol_at_cursor="parse_header",
        visible_code=code,
        diagnostics=[Diagnostic(
            severity="error", message='"group" is not a known attribute of "None"', line=ERROR.line,
            source="Pylance", code="reportOptionalMemberAccess",
        )],
    )  # fmt: skip


def prepared(
    now: int, facts: Facts | None = ERROR, code: str | None = CODE, *, along: bool = True,
    seconds: float = 600, room: Verdict = Verdict(True), through: ProviderId = "direct",
) -> Seen:  # fmt: skip
    """A request as the daemon makes it, or an example without ``facts``. ``code`` is what is in sight,
    and ``along`` says whether it may go. It can be sent for so many seconds more."""

    there = None if code is None else editor(code)
    made = example(there, code=along) if facts is None else clean(facts, there, code=along)
    way = route(LLMConfig(provider=through))
    return Seen(made, way, 49_100, room, now + round(1000 * seconds))


def requests(now: int) -> dict[str, RequestView]:
    name = f"ask_{'a' * 43}"

    def shown(facts: Facts = ERROR, code: str | None = CODE, **how: Any) -> Request:
        return Request("shown", name, "int_1", facts.rule, prepared(now, facts, code, **how))

    def read(code: str | None = CODE, **how: Any) -> Request:
        return Request("shown", name, seen=prepared(now, None, code, **how))

    failed = replace(shown(), stands="failed")
    states = {
        "being prepared": Request("preparing", about="int_1", rule="same error"),
        "shown": shown(),
        "without the code": shown(along=False),
        "without any code there": shown(code=None),
        "about a problem": shown(PROBLEM, along=False),
        "with a secret in it": shown(code=A_SECRET),
        "too late": shown(seconds=-1),
        "no money left": shown(room=Verdict(False, "enough")),
        "the other Macs are out of reach": shown(room=Verdict(False, "out of touch")),
        "through Amazon": shown(through="bedrock"),
        "long": shown(code=LONG),
        "in Chinese": shown(code=IN_CHINESE),
        "on its way": replace(shown(), stands="sending"),
        "it did not go": replace(failed, why="no_connection", went=False),
        "it went for nothing": replace(failed, why="no_step", went=True),
        "nobody can tell if it went": replace(failed, why="failed"),
        "nothing to read": Request("nothing", about="int_1", why="not_there"),
        "an example": read(along=False),
        "an example with the code": read(),
        "an example with lines that are made up": read(None),
        "an example with a secret in it": read(A_SECRET),
        "an example, through Google": read(along=False, through="vertex"),
        "an example, too late": read(along=False, seconds=-1),
        "put away": Request("gone", name, "int_1"),
    }
    told = {state: tell_request(request, now, rev=1) for state, request in states.items()}
    return {**told, "others look on": tell_request(shown(), now, rev=1, watched=True)}


def went(now: int, calendar: Calendar) -> dict[str, WentView]:
    opened, passed = Fate(True, "kept"), Fate(True, "run_out")
    instead, on_the_card = Fate(False, "turned_down"), Fate(True, None, open=True)
    fates: dict[str, Fate] = {}

    def row(
        ago: int, came: str, fate: Fate | None, facts: Facts = ERROR, receiver: str = "Anthropic",
        micros: int = 5_400, *, read: bool = False, answer: str = "", at_most: bool = False,
    ) -> Went:  # fmt: skip
        words = prepared(now, facts).outbound.words
        name = f"ask_{ago}"
        if fate is not None:
            fates[name] = fate
        question = Question(receiver, "Claude Sonnet 5.6", words, read)
        return Went(name, now - ago, question, came, answer, micros, at_most)

    said, amazon = in_words(PLAN), "Amazon Bedrock, in the United States"
    answered = row(4 * MINUTE_MS, ANSWERED, on_the_card, answer=said)
    week = [
        answered,
        row(2 * HOUR_MS, "no_step", instead, PROBLEM),
        row(20 * HOUR_MS, UNKNOWN, None, micros=49_100, at_most=True),
        row(26 * HOUR_MS, LATE, instead),
        row(50 * HOUR_MS, ANSWERED, opened, micros=12_800, read=True, answer=said),
        row(75 * HOUR_MS, "unusable", instead, answer=said),
        row(76 * HOUR_MS, "auth_error", instead, micros=0),
    ]
    mixed = [answered, row(30 * HOUR_MS, ANSWERED, passed, receiver=amazon, answer=said)]

    def told(*those: Went) -> WentView:
        return tell_went(those, fates.get, now, calendar)

    return {
        "nothing went": told(), "one": told(answered), "a week": told(*week),
        "to two of them": told(*mixed), "others look on": withheld(),
    }  # fmt: skip


def first_lines(now: int, calendar: Calendar) -> dict[str, ClaudeView]:
    def told(
        state: str = READY, came: str = WORKS, ago: int = MINUTE_MS, *, spent: float = 0.42,
        limit: float | None = 1.5, room: Verdict = Verdict(True), ahead: bool = False,
        **config: Any,
    ) -> ClaudeView:  # fmt: skip
        micros = round(limit * 1e6) if limit is not None else None
        last = LastWord(came, now - ago) if came else LastWord()
        way, gone = route(LLMConfig(**config)), Spent(round(spent * 1e6), micros)
        return tell_claude(How(way, state, last, gone, room, ahead), now, calendar)

    return {
        "asked when it is wanted": told(),
        "it goes ahead": told(ahead=True),
        "nobody was asked yet": told(came="", spent=0),
        "without a limit": told(spent=0.003, limit=None),
        "no key": told(NO_KEY, "", spent=0),
        "no sign-in": told(NO_KEY, "", spent=0, provider="vertex"),
        "a key that cannot be read": told(KEYCHAIN_SILENT, "", spent=0),
        "nobody pays at Google": told(NO_PROJECT, "", spent=0, provider="vertex"),
        "the key is not taken": told(came="auth_error"),
        "the key is not taken for days": told(came="auth_error", ago=50 * HOUR_MS, ahead=True),
        "the key is not taken at Amazon": told(came="auth_error", provider="bedrock"),
        "a key for a whole organization": told(came="workspace_missing"),
        "an account at its limit": told(came="account_limit"),
        "no access to the model": told(came="model_unavailable"),
        "an account that keeps nothing": told(came="retention_too_short"),
        "turned away": told(came="bad_request"),
        "no answer the last time": told(came="no_connection", ahead=True),
        "no answer since yesterday": told(came="busy", ago=24 * HOUR_MS, ahead=True),
        "at the limit": told(spent=1.48, room=Verdict(False, "enough")),
        "the other Macs are out of reach": told(room=Verdict(False, "out of touch")),
    }


__all__ = ["CODE", "ERROR", "PLAN", "PROBLEM", "editor", "first_lines", "prepared", "requests", "went"]
