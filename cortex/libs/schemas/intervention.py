"""What Cortex proposes.

A plan is what a model or a rule wrote. It is shown, and never allows anything:
what a person can agree to is an ``ActionManifest``.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


@dataclass
class AdapterCommand:
    """Something a planner would order. Nobody carries it out any more."""

    adapter: str
    action: str
    params: dict[str, object] = dc_field(default_factory=dict)


@dataclass
class ValidationResult:
    """Whether a plan can be shown, and what is wrong with it."""

    is_valid: bool
    errors: list[str] = dc_field(default_factory=list)
    warnings: list[str] = dc_field(default_factory=list)


_ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https"})
"""Addresses a suggestion may open. Any other kind can run code, or read files of
this Mac, once a browser is handed it."""

_EXACTLY_REVERSIBLE_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "open_url",
        "search_error",
        "highlight_tab",
        "resume_last_active_file",
        "open_workspace_file",
    }
)
"""Kinds that Cortex can make and take back exactly. ``manifest.CAPABILITIES`` says
how. This only fills in ``reversible``, which is shown and allows nothing."""

_TARGET_MAX_LEN: dict[str, int] = {
    "open_url": 2_048,
    "resume_last_active_file": 1_024,
    "open_workspace_file": 1_024,
    "search_error": 200,
    "save_session": 200,
    "prompt_micro_commit": 80,
    "start_timer": 32,
    "suggest_movement_break": 32,
    "take_biology_break": 32,
}
"""How long a target may be. A search that is a paragraph is not a search."""
_TARGET_MAX_LEN_OTHERWISE = 500


def generate_intervention_id() -> str:
    """Generate a unique intervention ID."""
    return f"int_{uuid4().hex[:12]}"


def _generate_action_id() -> str:
    return f"act_{uuid4().hex[:8]}"


class SuggestedAction(BaseModel):
    """A proposed action; only the transaction manifest can make it executable.

    Two kinds name their object in ``metadata``. ``highlight_tab`` has ``tab_id``,
    ``page`` (the first 16 hex digits of the SHA-256 of its address, made by the
    browser), ``tab_title`` and ``site`` (``https://docs.example.org``).
    ``open_workspace_file`` has ``repository`` (``github.com/owner/name``), ``path``
    within it, and ``line`` counted from 1.
    """

    action_id: str = Field(
        default_factory=_generate_action_id,
        description="Unique action identifier",
    )
    action_type: Literal[
        "close_tab",
        "group_tabs",
        "bookmark_and_close",
        "open_url",
        "search_error",
        "highlight_tab",
        "save_session",
        "copy_to_clipboard",
        "start_timer",
        "resume_last_active_file",
        "open_workspace_file",
        "prompt_micro_commit",
        "suggest_movement_break",
        "take_biology_break",
    ] = Field(..., description="Type of executable action")
    tab_index: int | None = Field(
        None,
        description="Place of the tab in the list the model was shown; it names no tab later on",
    )
    target: str = Field(
        "",
        max_length=2_048,
        description="URL for open_url, the words of a search, session name, etc.",
    )
    label: str = Field(
        ..., max_length=200, description="Human-readable button label"
    )
    reason: str = Field(
        "", max_length=300, description="Why this action helps"
    )
    category: Literal["recommended", "optional", "informational"] = Field(
        "recommended",
        description="How strongly recommended",
    )
    reversible: bool = Field(
        False,
        description=(
            "Presentation hint normalised from the transactional capability "
            "catalog; never execution authority"
        ),
    )
    group_id: str | None = Field(
        None, description="Groups related actions together"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="What names the object of the action, if the target does not",
    )
    catalog_id: str | None = Field(
        None,
        max_length=80,
        description="Optional curated intervention catalog identifier",
    )

    @field_validator("tab_index")
    @classmethod
    def _validate_tab_index(cls, v: int | None) -> int | None:
        if v is None:
            return v
        if v < 0:
            raise ValueError(
                f"tab_index must be non-negative; got {v}. The upper bound "
                "is enforced server-side against the live tab list."
            )
        return v

    @model_validator(mode="after")
    def _validate_target_for_action_type(self) -> SuggestedAction:
        """Refuse a target that is not what its kind of action expects.

        A model writes these, and what it writes can come from a web page.
        """

        longest = _TARGET_MAX_LEN.get(self.action_type, _TARGET_MAX_LEN_OTHERWISE)
        if len(self.target) > longest:
            raise ValueError(
                f"target too long for action_type={self.action_type!r}: "
                f"{len(self.target)} > {longest}"
            )
        if self.action_type == "search_error":
            self._be_one_line_of_words()
        # Without a target it can still be shown, as advice.
        if self.action_type == "open_url" and self.target:
            _check_address(self.target)
        if self.action_type == "open_workspace_file":
            _check_workspace_file(self.target, self.metadata)
        self.reversible = self.action_type in _EXACTLY_REVERSIBLE_ACTION_TYPES
        return self

    def _be_one_line_of_words(self) -> None:
        """What a search looks for is the target: all of it, and nothing else.

        It leaves this Mac, so it has to be what the card shows.
        """

        self.target = self.target.strip()
        if len(self.target.splitlines()) > 1:
            raise ValueError("search_error target must not contain line breaks")
        if str(self.metadata.get("search_query", self.target)).strip() != self.target:
            raise ValueError("search_error must not look for anything but its target")


def _check_address(target: str) -> None:
    try:
        parsed = urlparse(target)
    except ValueError as exc:
        raise ValueError(f"open_url target is not a parseable URL: {exc}") from exc
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES:
        raise ValueError(
            f"open_url target must use http or https scheme; got {parsed.scheme or '(no scheme)'!r}"
        )
    if not parsed.netloc:
        raise ValueError("open_url target must include a hostname")


def _check_workspace_file(target: str, metadata: dict[str, Any]) -> None:
    repository, path, line = (metadata.get(key) for key in ("repository", "path", "line"))
    if not isinstance(repository, str) or not 1 <= len(repository) <= 200:
        raise ValueError("open_workspace_file must name a repository")
    if (
        not isinstance(path, str)
        or len(path) > _TARGET_MAX_LEN["open_workspace_file"]
        or "\\" in path
        or "\0" in path
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise ValueError("open_workspace_file must name a path inside the repository")
    if not isinstance(line, int) or isinstance(line, bool) or line < 1:
        raise ValueError("open_workspace_file must name a line")
    if target not in ("", path):
        raise ValueError("open_workspace_file target must be its path")


class ErrorAnalysis(BaseModel):
    """LLM analysis of the current error."""

    error_type: str = Field(
        ..., description="Classified error type (syntax, import, type, runtime, etc.)"
    )
    root_cause: str = Field(
        ..., max_length=500, description="Identified root cause"
    )
    suggested_fix: str = Field(
        "", max_length=1000, description="Suggested code fix or approach"
    )
    search_query: str = Field(
        "", max_length=200, description="Pre-crafted search query for this error"
    )
    relevant_doc_url: str = Field(
        "", description="URL to relevant documentation, if identifiable"
    )
    failing_abstraction: str = Field(
        "", max_length=200, description="The specific abstraction or function that is failing"
    )
    symbol_location: str = Field(
        "", max_length=200, description="File:line location of the failing symbol"
    )
    root_cause_category: Literal[
        "type_mismatch", "null_reference", "missing_import", "logic_error",
        "api_misuse", "concurrency", "config", "other"
    ] = Field(
        "other", description="Classified root cause category"
    )
    minimal_edit: str = Field(
        "", max_length=1000, description="Smallest code change that fixes the issue"
    )


class CausalSignal(BaseModel):
    """P0 §3.9: one ranked driver behind the current state transition.

    The daemon emits a list of these (top 2-3) alongside each
    :class:`InterventionPlan` so the UI can render a structured "Why?"
    drilldown — name, current value, baseline, percent change, and a
    60-sample 1-Hz sparkline buffer. Unlike the legacy free-text
    ``causal_explanation`` string this payload is engine-computed, not
    LLM-composed, and is therefore safe to compare against observable
    values in the F09 verifier.

    Privacy: ``samples_60s`` is the most recent 60 seconds of 1-Hz
    aggregates only; raw frame data never enters this buffer.
    """

    name: str = Field(
        ..., max_length=40, description="Signal label (e.g. 'HRV', 'Tab switches')"
    )
    current_value: float = Field(
        ...,
        description="Latest 1-Hz aggregate observed by the daemon",
    )
    baseline_value: float | None = Field(
        None,
        description="User's personal baseline for this signal (None if unknown)",
    )
    unit: str = Field(
        ..., max_length=10, description="Display unit (ms, bpm, /min, °, …)"
    )
    delta_pct: float | None = Field(
        None, description="Percent change vs baseline; sign carries direction"
    )
    samples_60s: list[float] = Field(
        default_factory=list,
        max_length=60,
        description="Last 60 1-Hz samples for sparkline rendering",
    )
    severity: Literal["primary", "secondary", "tertiary"] = Field(
        "secondary",
        description="Rank of this signal within the explanation (primary first)",
    )


class MicroStep(BaseModel):
    """P0 §3.6: a single micro-step with toggleable completion status.

    Tracks the lifecycle of an intervention's individual next-actions so
    the daemon can persist progress across reconnects and the surfaces
    can render check/strike-through state idempotently.
    """

    text: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Human-readable step text shown to the user",
    )
    status: Literal["pending", "done", "skipped"] = Field(
        "pending",
        description="Current completion status",
    )
    started_at: datetime | None = Field(
        None,
        description="When the user first acted on this step (toggled non-pending)",
    )
    completed_at: datetime | None = Field(
        None,
        description="When the user marked this step done or skipped",
    )


class TabRecommendation(BaseModel):
    """LLM recommendation for a single tab."""

    tab_index: int = Field(..., description="Integer index into the context tab list")
    tab_title: str = Field("", description="Tab title for display")
    action: Literal["keep", "close", "group", "bookmark_and_close"] = Field(
        ..., description="Recommended action for this tab"
    )
    reason: str = Field("", max_length=200, description="Why this recommendation")
    relevance_score: float = Field(
        0.5, ge=0.0, le=1.0, description="Relevance to current task"
    )
    group_name: str | None = Field(
        None, description="Group name if action is 'group'"
    )


class TabRecommendations(BaseModel):
    """Complete tab triage from LLM."""

    tabs: list[TabRecommendation] = Field(default_factory=list)
    summary: str = Field(
        "", max_length=300, description="Summary of tab triage reasoning"
    )


class UIPlan(BaseModel):
    """UI manipulation plan from LLM."""

    dim_background: bool = Field(
        False, description="Whether to dim background windows"
    )
    show_overlay: bool = Field(
        True, description="Whether to show intervention overlay"
    )
    fold_unrelated_code: bool = Field(
        False, description="Whether to fold unrelated code in editor"
    )
    intervention_type: Literal[
        "overlay_only", "simplified_workspace", "guided_mode"
    ] = Field("overlay_only", description="Type of intervention")
    max_visible_lines: int = Field(
        40,
        ge=10,
        le=400,
        description="Half-window of source lines to keep visible around cursor",
    )


class InterventionPlan(BaseModel):
    """
    Complete intervention plan from LLM engine.

    This is the structured output the LLM produces, which is then
    validated and executed by the intervention engine.
    """

    intervention_id: str = Field(
        default_factory=generate_intervention_id,
        description="Unique intervention identifier",
    )
    level: Literal["overlay_only", "simplified_workspace", "guided_mode"] = Field(
        ..., description="Intervention severity level"
    )
    situation_summary: str = Field(
        ..., max_length=500, description="1-2 sentence summary of situation"
    )
    headline: str = Field(
        ..., max_length=100, description="Headline for overlay (< 15 words)"
    )
    primary_focus: str = Field(
        ..., max_length=200, description="The one thing to focus on"
    )
    micro_steps: list[MicroStep] = Field(
        ..., min_length=1, max_length=3, description="1-3 concrete next steps"
    )
    hide_targets: list[str] = Field(
        default_factory=list, description="Elements to hide/fold"
    )
    ui_plan: UIPlan = Field(..., description="UI manipulation instructions")
    tone: Literal["direct", "supportive", "minimal"] = Field(
        "direct", description="Tone of intervention text"
    )
    suggested_actions: list[SuggestedAction] = Field(
        default_factory=list, description="Executable actions the user can approve"
    )
    error_analysis: ErrorAnalysis | None = Field(
        None, description="Detailed error analysis with suggested fixes"
    )
    tab_recommendations: TabRecommendations | None = Field(
        None, description="Per-tab keep/close/group recommendations"
    )
    causal_explanation: str = Field(
        "", max_length=500, description="Why Cortex triggered this intervention, referencing specific signals"
    )
    # C3 (audit): the URL/context of the active tab at trigger time. The
    # daemon stamps this from the active-tab context when building the
    # INTERVENTION_TRIGGER; the browser extension's state-guards read
    # ``plan.trigger_url`` to scope an intervention to the page that
    # provoked it (e.g. suppress a stale overlay after the user has
    # navigated away). ``None`` when the daemon had no active-tab URL to
    # attribute (no browser client connected, or a non-browser trigger).
    trigger_url: str | None = Field(
        None,
        max_length=2048,
        description=(
            "URL of the active tab at trigger time, stamped by the daemon "
            "so surfaces can scope the intervention to its originating "
            "page. None when no active-tab URL was available."
        ),
    )
    # P0 §3.9: structured rationale companion to ``causal_explanation``.
    # Maximum three entries (primary + secondary + tertiary), ranked by
    # |z-score| against the user's baselines. Surfaces in the "Why?"
    # drilldown on every surface. Empty when the daemon could not
    # attribute the trigger (cold-start baselines, missing features).
    causal_signals: list[CausalSignal] = Field(
        default_factory=list,
        max_length=3,
        description="2-3 dominant signals behind the trigger; first is primary",
    )
    consent_level: Literal[
        "observe", "suggest", "preview", "reversible_act", "autonomous_act"
    ] = Field(
        "suggest", description="Consent ladder level for this intervention"
    )
    plan_warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal validation or grounding warnings to surface in debug UI",
    )
    # F20 / F27 / F29 (audit): non-payload metadata stamped by the
    # daemon. Free-form on purpose so future findings can stash
    # additional non-LLM-controlled hints without bumping the wire
    # schema each time. Known keys:
    #   - ``source`` ∈ {``llm``, ``fallback``} — F27, distinguishes
    #     real-LLM plans from rule-based fallbacks.
    #   - ``fallback_reason`` ∈ {``circuit_open``, ``retries_exhausted``,
    #     ``budget_killed``, ``rule_based``} — F27/F20.
    #   - ``budget_killed`` (bool) — F20, daily-cost kill-switch fired.
    #   - ``context_truncated_sections`` (list[str]) — F29, names of
    #     prompt sections the budget enforcer trimmed.
    # The dismissal-model training pipeline reads ``source`` and skips
    # outcomes from fallback origins so cold-start dismissals don't
    # poison personalisation. Never trust this field for executor
    # decisions — it is purely an observability hint.
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Daemon-stamped plan metadata (e.g. {'source': 'fallback'}) "
            "and prompt-budget telemetry (e.g. "
            "{'context_truncated_sections': ['terminal_errors']}). "
            "Never trust this field for executor decisions — it is "
            "purely an observability hint."
        ),
    )

    @field_validator("micro_steps", mode="before")
    @classmethod
    def _coerce_micro_step_strings(cls, v: Any) -> Any:
        """P0 §3.6: accept legacy list[str] payloads for backward compat.

        Older callers (rule-based fallback planner, LLM JSON responses,
        cached SESSION_RECAP envelopes) emit plain strings. Coerce them
        into MicroStep objects with status='pending' so the same shape
        works for both wire-level and storage-level deserialisation.
        """
        if isinstance(v, list) and v and all(isinstance(item, str) for item in v):
            return [{"text": item, "status": "pending"} for item in v]
        return v

    @property
    def is_valid(self) -> bool:
        """Validate intervention plan constraints."""
        if len(self.headline.split()) > 15:
            return False
        if len(self.micro_steps) < 1 or len(self.micro_steps) > 3:
            return False
        if not self.situation_summary or not self.primary_focus:
            return False
        return True

    @property
    def is_destructive(self) -> bool:
        """Check whether a proposal can discard unreconstructable user state.

        Uses action_type checking instead of substring matching on labels,
        which avoids false positives on benign labels like 'Close New Tab'.
        Closing a browser tab is destructive for Cortex: reopening its URL does
        not reconstruct browser-owned session identity, history, form state,
        scroll position, or live media state. Bookmarking the URL first does
        not change that classification.
        """
        destructive_action_types = {
            "delete_file",
            "delete_project",
            "close_application",
            "discard_changes",
            "close_tab",
            "bookmark_and_close",
        }
        for action in self.suggested_actions:
            if action.action_type in destructive_action_types:
                return True
        return False
