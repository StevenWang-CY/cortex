"""What Claude may answer, and what Cortex makes of it.

An answer has a headline, a sentence and one step, in a form that both sides enforce. Everything
else in a plan belongs to Cortex. Of the step, Claude says only which kind it is and what it is
about. What stands on the button is said by Cortex, from what the button does. Only a page has a
name that nobody here could know, and that is taken only if its address bears it out.

A page on the screen may have had a hand in every word of it. So nothing of it comes to a card with
letters that nobody sees, and none of its words sends somebody to a site.
"""

from __future__ import annotations

import copy
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from cortex.libs.llm.wire import Heard
from cortex.libs.schemas.context import llm_visible_tab_indices
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.services.intervention_engine.planner import prepare_plan
from cortex.services.llm_engine.addresses import SITES, digests_of, fits, known_page, sites_in
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Here, Outbound
from cortex.services.llm_engine.redaction import redact_text, without_invisible
from cortex.services.presentation.words import sentence

# -- the form of an answer --------------------------------------------------


def _as_it_looks(text: str) -> str:
    """On one line, and without a letter that nobody sees."""

    return " ".join(without_invisible(text).split())


Said = Annotated[str, AfterValidator(_as_it_looks)]


class _Closed(BaseModel):
    # Without a docstring, because that would become part of the schema.
    model_config = ConfigDict(extra="forbid")


class DraftStep(_Closed):
    """What the button does."""

    kind: Literal["open_page", "search", "go_to_tab", "show_line", "nothing"]
    address: Said | None = Field(
        description="For open_page: the whole https address, without a question mark"
    )
    name: Said | None = Field(description="For open_page: what the page is called")
    search: Said | None = Field(
        description="For search, and for open_page as well: what to look for"
    )
    tab: int | None = Field(description="For go_to_tab: the number after the word Tab")
    line: int | None = Field(description="For show_line: the number of the line")


class PlanDraft(_Closed):
    """One suggestion."""

    headline: Said = Field(description="What is wrong or has happened, in at most twelve words")
    step: DraftStep
    summary: Said = Field(description="What helps with it, in one sentence")


_NOT_IN_THE_GRAMMAR: Final = frozenset(
    {
        "default", "title", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "multipleOf", "minLength", "maxLength", "pattern", "format", "minItems", "maxItems",
        "uniqueItems", "minProperties", "maxProperties",
    }
)  # fmt: skip
"""Keywords that structured outputs do not take."""


def structured_output_schema() -> dict[str, Any]:
    """The schema of :class:`PlanDraft` as a request carries it: every object is closed
    and every field required. What does not apply is null."""

    schema = _tighten(copy.deepcopy(PlanDraft.model_json_schema()))
    assert isinstance(schema, dict)
    return schema


def _tighten(node: Any) -> Any:
    if isinstance(node, list):
        return [_tighten(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in {"properties", "$defs"}:
            # Names of ours, not keywords.
            out[key] = {name: _tighten(sub) for name, sub in value.items()}
        elif key not in _NOT_IN_THE_GRAMMAR:
            out[key] = _tighten(value)
    if "properties" in out:
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    return out


# -- what came back ---------------------------------------------------------

STOPPED: Final = {
    "refusal": "refusal",
    "max_tokens": "max_tokens_truncated",
    "model_context_window_exceeded": "context_window_exceeded",
}
"""Why Claude may stop before there is an answer. The same question would end the same."""


def read_answer(heard: Heard, outbound: Outbound) -> InterventionPlan:
    """The plan in an answer. Raises :class:`~cortex.services.llm_engine.client.PlannerError` if
    there is none, with nothing in it of what Claude has written."""

    if heard.stopped in STOPPED:
        raise PlannerError(STOPPED[heard.stopped], went=True)
    if heard.stopped != "end_turn" or heard.text is None:
        # It never fitted the schema, or it was not finished.
        raise _unusable("it was not finished")
    try:
        draft = PlanDraft.model_validate_json(heard.text)
    except ValidationError as error:
        wrong = f"{error.error_count()} mistakes in its form"
    else:
        return draft_to_plan(draft, outbound)
    raise _unusable(wrong)


def draft_to_plan(draft: PlanDraft, outbound: Outbound) -> InterventionPlan:
    """A plan with the one step of the draft. Raises if the step leads nowhere."""

    if draft.step.kind == "nothing":
        raise PlannerError("no_step", went=True)
    headline, summary = _headline(draft.headline), _sentence(draft.summary, 500)
    if not (_says_something(headline) and _says_something(summary)):
        raise _unusable("it says nothing")
    if _strange_sites(f"{headline} {summary}", outbound):
        # The one site that a card sends somebody to is that of its button.
        raise _unusable("there is an address in the text")
    step = _step(draft.step, outbound)
    plan = InterventionPlan(
        level="overlay_only",
        headline=headline,
        situation_summary=summary,
        primary_focus=step.label,
        micro_steps=[MicroStep.model_validate({"text": step.label})],
        ui_plan=UIPlan.model_validate({}),
        suggested_actions=[step],
    )
    tried = plan.model_copy(deep=True)
    checked, _ = prepare_plan(tried, tab_count=len(outbound.here.tabs))
    if not checked.is_valid or not tried.suggested_actions:
        raise _unusable("a card cannot show it")
    return plan


def _unusable(why: str) -> PlannerError:
    return PlannerError("invalid_response", why, went=True)


def in_words(plan: InterventionPlan) -> str:
    """The same as somebody would read it on a card. The last line says what its button does."""

    [step] = plan.suggested_actions
    does = {
        "open_url": f"Open {step.label}, {step.target}", "highlight_tab": f"Go to {step.label}",
        "resume_last_active_file": f"Show {step.label}",
    }.get(step.action_type, step.label)  # fmt: skip
    return f"{plan.headline}\n{plan.situation_summary}\n{does}"


# -- the step ---------------------------------------------------------------


def _step(step: DraftStep, outbound: Outbound) -> SuggestedAction:
    match step.kind:
        case "open_page" if step.address:
            return _page(step.address, step, outbound)
        case "search" if step.search:
            return _search(step.search, outbound)
        case "go_to_tab" if step.tab is not None:
            return _shown_tab(step.tab, outbound)
        case "show_line" if step.line is not None:
            return _line(step.line, outbound)
    raise _unusable(f"{step.kind} without what belongs to it")


def _page(address: str, step: DraftStep, outbound: Outbound) -> SuggestedAction:
    target = known_page(address)
    same = digests_of(address) | (digests_of(target) if target else frozenset())
    for number, tab in enumerate(outbound.here.tabs):
        if tab.page in same:
            # Nobody needs a page twice.
            return _tab(number, outbound.here)
    if target is None:
        return _search(step.search or step.name or "", outbound)
    called = step.name or ""
    if not fits(called, target):
        called = target.removeprefix("https://").removeprefix("www.").rstrip("/")
    return SuggestedAction(action_type="open_url", target=target, label=_cut(called, 80))


def _search(words: str, outbound: Outbound) -> SuggestedAction:
    cleaned = redact_text(_cut(words, 160), max_chars=160)
    if not _says_something(cleaned.value) or cleaned.redactions or "[REDACTED" in words:
        raise _unusable("nobody should look for that")
    if _strange_sites(cleaned.value, outbound):
        raise _unusable("there is an address in what to look for")
    return SuggestedAction(
        action_type="search_error", target=cleaned.value, label=f"Search for {cleaned.value}"
    )


def _shown_tab(number: int, outbound: Outbound) -> SuggestedAction:
    browser = outbound.context.browser_context
    if browser is None or number not in llm_visible_tab_indices(browser.all_tabs):
        raise _unusable("nobody has shown it such a tab")
    return _tab(number, outbound.here)


def _tab(number: int, here: Here) -> SuggestedAction:
    """``number`` is the place of the tab. Which one that is by then, only the browser can say."""

    tab = here.tabs[number]
    if tab.in_front:
        raise _unusable("that is in front already")
    name = _cut(_as_it_looks(tab.title), 200) or "that tab"
    return SuggestedAction(action_type="highlight_tab", tab_index=number, label=name)


def _line(number: int, outbound: Outbound) -> SuggestedAction:
    editor = outbound.context.editor_context
    if editor is None or not editor.file_path or not outbound.here.file:
        raise _unusable("nobody has shown it a file")
    named = f"{editor.file_path}, line {number}:"
    if named not in outbound.words and number not in {bad.line for bad in editor.diagnostics}:
        # The code goes without numbers, so this one was counted or made up.
        raise _unusable("nobody has named that line")
    return SuggestedAction(
        action_type="resume_last_active_file",
        target=f"{outbound.here.file}:{number}",
        label=f"{editor.file_path}, line {number}",
    )


# -- the words --------------------------------------------------------------


def _says_something(text: str) -> bool:
    return any(char.isalnum() for char in text)


def _strange_sites(text: str, outbound: Outbound) -> frozenset[str]:
    """Those that a text names, and that neither the work of the person does nor anybody here
    knows. An error may well be about a site."""

    return sites_in(text) - outbound.here.sites - SITES


def _headline(text: str) -> str:
    """At most as many words as a card has room for. A good answer is not thrown away for a word
    too many."""

    words = text.split()
    return _sentence(text if len(words) <= 15 else f"{' '.join(words[:15])}…", 100)


def _sentence(text: str, longest: int) -> str:
    """It begins and ends like one of Cortex's own."""

    return _cut(sentence(text.rstrip("!")), longest)


def _cut(text: str, longest: int) -> str:
    """Between two words, if it is too long."""

    if len(text) <= longest:
        return text
    head = text[: longest - 1]
    return f"{head[: head.rfind(' ')] if ' ' in head[longest // 2 :] else head}…"


__all__ = [
    "STOPPED",
    "DraftStep",
    "PlanDraft",
    "draft_to_plan",
    "in_words",
    "read_answer",
    "structured_output_schema",
]
