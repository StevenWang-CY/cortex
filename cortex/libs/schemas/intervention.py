"""What Cortex proposes.

A plan is what a model or a rule wrote. It is shown, and never allows anything:
what a person can agree to is an ``ActionManifest``.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field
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


class MicroStep(BaseModel):
    """What to do next, in a few words."""

    text: str = Field(..., min_length=1, max_length=200)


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
    """What a rule or a model proposes, in words and as steps.

    It is shown and carried out by nobody: a person agrees to the ``ActionManifest`` that is made
    of its steps.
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
    ui_plan: UIPlan = Field(..., description="UI manipulation instructions")
    suggested_actions: list[SuggestedAction] = Field(
        default_factory=list, description="Executable actions the user can approve"
    )
    causal_explanation: str = Field(
        "", max_length=500, description="Why it is proposed: the facts that the rule went by"
    )
    plan_warnings: list[str] = Field(
        default_factory=list, description="Which of the steps are not offered, and why"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Who has written it: {'source': 'rules', 'rule': 'adrift'}. It is for"
        " whoever looks for a mistake, and decides nothing",
    )

    @field_validator("micro_steps", mode="before")
    @classmethod
    def _may_come_as_mere_text(cls, steps: Any) -> Any:
        """A step is what it says, so whoever writes a plan may give just that."""

        if isinstance(steps, list) and all(isinstance(step, str) for step in steps):
            return [{"text": step} for step in steps]
        return steps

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
