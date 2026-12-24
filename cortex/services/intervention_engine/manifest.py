"""What Cortex can change, and the exact list of changes behind a suggestion.

A suggestion may say anything. Agreed to can be only what is in the table below,
because only for those does a program exist that makes the change, looks at it,
and takes it back without taking anything else along. All the rest stays advice:
a tab that is closed loses its history and what was typed into it, a tab that is
grouped may be pulled out of a group its owner made, and an editor does not say
which lines were folded before.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.intervention_transaction import ActionManifest, ManifestAction
from cortex.services.consent.policy import KINDS, ConsentPolicy

MANIFEST_MS = 300_000
PERMISSION_MS = 30_000
"""How long an approval holds. A participant takes none that outlives its manifest, so an
offer ends that much earlier. Whoever agrees in its last moment has the whole time too."""


@dataclass(frozen=True, slots=True)
class Capability:
    """A change some program can make."""

    executor: Literal["browser", "editor"]
    """The kind of program."""
    reverse: str
    """Its word for taking the change back."""


CAPABILITIES: Mapping[str, Capability] = MappingProxyType(
    {
        "open_url": Capability("browser", "close_created_tab"),
        "search_error": Capability("browser", "close_created_tab"),
        "highlight_tab": Capability("browser", "restore_active_tab"),
        "resume_last_active_file": Capability("editor", "restore_active_file"),
        "open_workspace_file": Capability("editor", "restore_active_file"),
    }
)


def build_action_manifest(
    plan: InterventionPlan,
    _commands: Sequence[object] = (),
    *,
    consent_policy: ConsentPolicy,
    clock: Clock | None = None,
) -> ActionManifest:
    """Write down exactly what a person could agree to in this plan.

    Every step carries the whole suggestion as it is shown, so that nobody acts
    on a copy that has changed since. What cannot be done, or is switched off here,
    is left out, and the plan says so in its warnings. ``_commands`` is not read: a
    planner cannot order anything.
    """

    now = clock or SYSTEM_CLOCK
    steps: list[ManifestAction] = []
    for suggested in plan.suggested_actions:
        kind, shown = suggested.action_type, suggested.model_dump(mode="json")
        known = CAPABILITIES.get(kind)
        if known is None or not _is_exact(kind, shown):
            _warn(plan, f"non-executable suggested action omitted: {kind}")
            continue
        if not consent_policy.allows(kind):
            _warn(plan, f"switched off here: {kind}")
            continue
        steps.append(
            ManifestAction.from_parameters(
                action_id=suggested.action_id,
                ordinal=len(steps),
                executor=known.executor,
                capability=kind,
                parameters={"suggested_action": shown},
                reverse_capability=known.reverse,
                workspace_mutation=True,
                required_consent_level=KINDS[kind],
                source="suggested_action",
            )
        )
    return ActionManifest.create(
        intervention_id=plan.intervention_id,
        actions=steps,
        created_at_unix_ms=now.unix_ms(),
        created_at_mono_ns=now.monotonic_ns(),
        boot_id=now.boot_id,
        ttl_ms=MANIFEST_MS,
    )


def renewed(manifest: ActionManifest, clock: Clock, *, lasts_ms: int = MANIFEST_MS) -> ActionManifest:
    """The same changes, offered from now on. What somebody has seen of them still names them."""

    return ActionManifest.create(
        intervention_id=manifest.intervention_id,
        actions=manifest.body.actions,
        created_at_unix_ms=clock.unix_ms(),
        created_at_mono_ns=clock.monotonic_ns(),
        boot_id=clock.boot_id,
        ttl_ms=lasts_ms,
    )


def check_manifest(manifest: ActionManifest) -> None:
    """Raise unless Cortex can make every step, and take it back.

    The digest proves that a manifest is unaltered. It does not prove that it
    ever made sense.
    """

    for step in manifest.body.actions:
        known = CAPABILITIES.get(step.capability)
        if known is None or step.executor != known.executor:
            raise ValueError(f"manifest capability has invalid executor: {step.capability}")
        if step.reverse_capability != known.reverse:
            raise ValueError(f"manifest capability has invalid inverse: {step.capability}")
        if not step.workspace_mutation or step.source != "suggested_action":
            raise ValueError(f"manifest step was never suggested as a change: {step.capability}")


def searched_for(shown: Mapping[str, Any]) -> str:
    """The words a ``search_error`` looks for, read off the suggestion in the manifest.

    They are the ``target`` and stand nowhere else. ``SuggestedAction`` sees to it that
    they are one line of at most 200 letters. The card says all of them, and the browser
    looks for nothing more.
    """

    return str(shown["target"])


def _is_exact(kind: str, shown: Mapping[str, Any]) -> bool:
    """Whether it says which page, tab, file or search it means.

    The place of a tab in its window is not enough. It changes with every tab that
    is opened or closed, and the browser's number for a tab may belong to another
    page by the time somebody agrees.
    """

    if kind == "highlight_tab":
        tab, page = shown["metadata"].get("tab_id"), shown["metadata"].get("page")
        return isinstance(tab, int) and tab >= 0 and isinstance(page, str) and page != ""
    if kind == "search_error":
        return searched_for(shown) != ""
    return kind == "open_workspace_file" or shown["target"] != ""


def _warn(plan: InterventionPlan, warning: str) -> None:
    if warning not in plan.plan_warnings:
        plan.plan_warnings.append(warning)


__all__ = [
    "CAPABILITIES",
    "MANIFEST_MS",
    "PERMISSION_MS",
    "Capability",
    "build_action_manifest",
    "check_manifest",
    "renewed",
    "searched_for",
]
