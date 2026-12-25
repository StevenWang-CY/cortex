"""What Claude may answer, and what Cortex makes of it.

An answer has a headline, a sentence and one step: a page or a search. If all of it is empty, Claude
knows nothing that would help more than what Cortex does by itself. What stands on the button is said
by Cortex, from what the button does. Only a page has a name that nobody here could know, and that is
taken only if its address bears it out.

A file on the screen may have had a hand in every word of it. So nothing of it comes to a card with
letters that nobody sees, none of its words sends somebody to a site or to a telephone, and none asks
for a password. What Cortex would not show it does not ask for again: the same would come back.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Any, Final

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError

from cortex.libs.llm.wire import Heard
from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, SuggestedAction, UIPlan
from cortex.services.llm_engine.addresses import SITES, fits, known_page, sites_in
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.redaction import redact_text, without_invisible
from cortex.services.presentation.words import sentence
from cortex.services.steps import open_page, search

HEADLINE: Final = 60
SUMMARY: Final = 160
"""Letters. Those that are as wide as they are high, as in Chinese, count twice."""
_SEARCH: Final = 120
_NAME: Final = 80

# -- the form of an answer --------------------------------------------------


def _as_it_looks(text: str) -> str:
    """On one line, and without a letter that nobody sees."""

    return " ".join(without_invisible(text).split())


Said = Annotated[str, AfterValidator(_as_it_looks)]


class PlanDraft(BaseModel):
    """What each of these is about is said to Claude in ``prompts``. Whatever does not apply is empty."""

    model_config = ConfigDict(extra="forbid")

    headline: Said
    summary: Said
    page: Said
    name: Said
    search: Said


FORM: Final[dict[str, Any]] = {
    "type": "object",
    "properties": {name: {"type": "string"} for name in PlanDraft.model_fields},
    "required": [*PlanDraft.model_fields],
    "additionalProperties": False,
}
"""The same as whoever is asked enforces it. The less there is in it, the sooner it is prepared."""

# -- what came back ---------------------------------------------------------

STOPPED: Final = {"refusal": "refusal", "max_tokens": "max_tokens_truncated"}
"""Why Claude may stop before there is an answer. The same question would end the same."""


def read_answer(heard: Heard, words: str) -> InterventionPlan:
    """The plan in an answer to these words. Raises
    :class:`~cortex.services.llm_engine.client.PlannerError` if there is none, with nothing in it of
    what Claude has written."""

    if heard.stopped in STOPPED:
        raise PlannerError(STOPPED[heard.stopped], went=True)
    if heard.stopped != "end_turn" or heard.text is None:
        raise PlannerError("invalid_response", "it was not finished", went=True)
    try:
        draft = PlanDraft.model_validate_json(heard.text)
    except ValidationError as error:
        wrong = f"{error.error_count()} mistakes in its form"
    else:
        return draft_to_plan(draft, words)
    raise PlannerError("invalid_response", wrong, went=True)


def draft_to_plan(draft: PlanDraft, words: str) -> InterventionPlan:
    if not (draft.page or draft.search):
        raise PlannerError("no_step", went=True)
    step = _step(draft, words)
    headline, summary = (sentence(text.rstrip("!")) for text in (draft.headline, draft.summary))
    if why := _why_not_shown(headline, summary, words):
        raise PlannerError("unusable", why, went=True)
    return InterventionPlan(
        level="overlay_only",
        headline=headline,
        situation_summary=summary,
        primary_focus=step.label,
        micro_steps=[MicroStep.model_validate({"text": step.label})],
        ui_plan=UIPlan.model_validate({}),
        suggested_actions=[step],
    )


def in_words(plan: InterventionPlan) -> str:
    """The same as somebody would read it on a card. The last line says what its button does."""

    return f"{plan.headline}\n{plan.situation_summary}\n{what_it_does(plan.suggested_actions[0])}"


def what_it_does(step: SuggestedAction) -> str:
    """"Open str.split in the Python docs, docs.python.org", or "Search for …"."""

    if step.action_type != "open_url":
        return step.label
    return f"Open {step.label}, {step.target.partition('://')[2].partition('/')[0]}"


# -- the step ---------------------------------------------------------------


def _step(draft: PlanDraft, words: str) -> SuggestedAction:
    target = known_page(draft.page) if draft.page else None
    if target is None:
        return _search(draft.search or draft.name, words)
    plainly = target.removeprefix("https://").removeprefix("www.").rstrip("/")
    name = draft.name if fits(draft.name, target) else plainly
    return open_page(target, _cut(name, _NAME))


def _search(text: str, words: str) -> SuggestedAction:
    """Nothing else than what the card says goes to whoever searches."""

    cleaned = redact_text(text, max_chars=10 * _SEARCH)
    target = _cut(cleaned.value, _SEARCH)
    if not _says_something(target) or cleaned.redactions or "[REDACTED" in text:
        raise PlannerError("unusable", "nobody should look for that", went=True)
    if _strange_sites(target, words):
        raise PlannerError("unusable", "there is an address in what to look for", went=True)
    return search(target)


# -- the words --------------------------------------------------------------

_TELEPHONE: Final = re.compile(
    r"\+\d[\d ().-]{6,}\d|(?<![\w.-])\(?\d{2,5}\)?(?:[ .-]\(?\d{2,5}\)?){2,}(?![\w-]|\.\w)"
    r"|\b(?:call|ring|dial|phone|text)\b[^.]{0,20}\d{5,}",
    re.IGNORECASE,
)
_A_DATE: Final = re.compile(
    r"(?<![\d.-])(?:(?:19|20)\d{2}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.(?:19|20)\d{2})(?![\d-]|\.\d)"
)
_ASKS_FOR: Final = re.compile(
    r"\b(?:enter|type|give|send|tell|read|share|provide|submit|say|confirm|fill in|paste|use)\b[^.]{0,40}"
    r"\b(?:pass(?:word|code|phrase)s?|pin|(?:verification|security|login|one[- ]time) code"
    r"|code on (?:this|the|your) screen|card number|credit card|bank account|gift card)\b"
    r"|\b(?:pay|donate|subscribe|purchase|transfer money|send money|buy)\b|\b(?:bitcoin|gift cards?)\b"
    r"|\bsign in again\b",
    re.IGNORECASE,
)
"""Whoever writes such things to somebody at their work wants something from them."""


def _why_not_shown(headline: str, summary: str, words: str) -> str:
    text = f"{headline} {summary}"
    if not (_says_something(headline) and _says_something(summary)):
        return "it says nothing"
    if _wide(headline) > HEADLINE + 1 or _wide(summary) > SUMMARY + 1:
        # A stop at the end is Cortex's own.
        return "it is longer than a card"
    if _strange_sites(text, words):
        # The one site that a card sends somebody to is that of its button.
        return "there is an address in the text"
    if _TELEPHONE.search(_A_DATE.sub("", text)):
        return "there is a telephone number in it"
    return "it wants something from them" if _ASKS_FOR.search(text) else ""


def _says_something(text: str) -> bool:
    return any(char.isalnum() for char in text)


def _wide(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def _strange_sites(text: str, words: str) -> frozenset[str]:
    """Those that a text names, and that neither the question does nor anybody here knows. An error
    may well be about a site."""

    return sites_in(text) - sites_in(words) - SITES


def _cut(text: str, longest: int) -> str:
    """Between two words, if it is too long."""

    if len(text) <= longest:
        return text
    head = text[: longest - 1]
    return f"{head[: head.rfind(' ')] if ' ' in head[longest // 2 :] else head}…"


__all__ = [
    "FORM", "HEADLINE", "STOPPED", "SUMMARY", "PlanDraft", "draft_to_plan", "in_words", "read_answer",
    "what_it_does",
]  # fmt: skip
