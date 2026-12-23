"""What the person has chosen, kept by the daemon.

Only what somebody chose is written down. Whatever they never touched follows the
configuration, also when an update brings a better default. A change holds as soon as it is
made, and one that cannot hold is refused by name, without a word about the others.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import ValidationError

from cortex.libs.config.settings import CortexConfig
from cortex.libs.ports.store import Store
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.keeping.week import week_of, week_of_parts

logger = logging.getLogger(__name__)

NO_SUCH = "There is no such setting"
OTHER_TERMS = "What may be sent has changed since. Read it again first"


class Settings:
    """Keeps them. ``changed`` hears the names of what holds now and did not before."""

    def __init__(
        self,
        store: Store,
        config: CortexConfig,
        changed: Callable[[frozenset[str]], None],
    ) -> None:
        self._terms = config.llm.privacy.required_consent_revision
        self._defaults = from_config(config)
        self._changed = changed
        self._record = Record(store, "settings", lambda: {"chosen": self._chosen})
        self._chosen: dict[str, Any] = {}
        self._now = self._defaults
        self.nothing_chosen = True
        """Nobody has ever chosen anything here. An older window may know better."""
        self.written = True
        """Whether the last change will still hold after a restart."""

    @property
    def now(self) -> Chosen:
        """What holds."""

        return self._now

    async def load(self) -> None:
        kept = await self._record.read()
        self.nothing_chosen = not kept
        for name, why in self._take(_through_whom(kept.get("chosen", {}))).items():
            logger.warning("The setting %s from an earlier version does not hold: %s", name, why)

    async def change(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        """Take what can hold. Returns what cannot, and why not."""

        if wanted.get("claude"):
            # They have agreed to whoever stands there now. Another default is no yes to another.
            wanted = {"claude_through": self._now.claude_through, **wanted}
        refused = self._take(wanted)
        self.nothing_chosen = False
        self.written = await self._record.write()
        return refused

    async def take_over(self, older: Mapping[str, Any]) -> None:
        """What a window up to 0.6 kept by itself. It counts only if nobody chose here yet."""

        if self.nothing_chosen:
            await self.change(from_older(older, self._terms))

    def _take(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        before, refused = self._now, {}
        for name, value in wanted.items():
            if name not in Chosen.model_fields:
                refused[name] = NO_SUCH
                continue
            if name == "quiet_hours":
                value = week_of(value)
            try:
                Chosen.model_validate({**self._now.model_dump(), name: value})
            except ValidationError as error:
                refused[name] = error.errors()[0]["msg"]
                continue
            self._chosen[name] = value
            self._now = self._with_defaults()
        if self._now.claude and self._now.claude_terms != self._terms:
            # Somebody agreed to other terms. That is no yes to these.
            self._chosen["claude"] = False
            self._now = self._with_defaults()
            if "claude" in wanted:
                refused["claude"] = OTHER_TERMS
        self._tell(before)
        return refused

    def _with_defaults(self) -> Chosen:
        return Chosen.model_validate({**self._defaults.model_dump(), **self._chosen})

    def _tell(self, before: Chosen) -> None:
        names = Chosen.model_fields
        other = frozenset(n for n in names if getattr(before, n) != getattr(self._now, n))
        if other:
            self._changed(other)


def _through_whom(chosen: Mapping[str, Any]) -> Mapping[str, Any]:
    """There was only Bedrock at first, and nobody wrote down that it was theirs."""

    return {"claude_through": "bedrock", **chosen} if chosen.get("claude") else chosen


# -- the configuration ------------------------------------------------------


def from_config(config: CortexConfig) -> Chosen:
    """What holds if nobody has chosen anything."""

    speaking, claude = config.intervention, config.llm
    return Chosen.model_validate(
        {
            "execution_mode": speaking.execution_mode,
            "suggestions_an_hour": speaking.max_interventions_per_hour,
            "cooldown_seconds": speaking.cooldown_seconds,
            "breaks": speaking.enable_focus_break_reminders,
            "break_after_minutes": speaking.focus_break_interval_minutes,
            "claude": claude.privacy.external_transport_enabled,
            "claude_terms": claude.privacy.consent_revision,
            "claude_through": claude.provider,
            "dollars_a_day": claude.daily_cost_budget_usd,
        }
    )


def into_config(settings: Chosen, config: CortexConfig) -> None:
    """Many parts read the configuration each time they need it. Let them find this."""

    speaking, claude = config.intervention, config.llm
    speaking.execution_mode = settings.execution_mode
    speaking.max_interventions_per_hour = settings.suggestions_an_hour
    speaking.cooldown_seconds = settings.cooldown_seconds
    speaking.enable_focus_break_reminders = settings.breaks
    speaking.focus_break_interval_minutes = settings.break_after_minutes
    claude.provider = settings.claude_through
    claude.daily_cost_budget_usd = settings.dollars_a_day
    claude.privacy.planner_mode = "external_redacted" if settings.claude else "no_llm"
    claude.privacy.external_context_enabled = settings.claude
    claude.privacy.consent_revision = settings.claude_terms if settings.claude else ""


# -- what windows up to 0.6 kept --------------------------------------------

_SAME = {
    "interventions_enabled": "suggestions",
    "cooldown_seconds": "cooldown_seconds",
    "input_telemetry_enabled": "keyboard_and_mouse",
}
_NOBODY_CHOSE = {"cooldown_seconds": 60}
"""These windows wrote down everything they showed, and this is how it was for everybody."""


def from_older(kept: Mapping[str, Any], terms: str) -> dict[str, Any]:
    """The same choices under the names they have here.

    A pause is not among them: the daemon kept that itself. Neither is what no longer
    exists, such as a level of sensitivity or a camera that is open all day.
    """

    chosen = {
        here: kept[there]
        for there, here in _SAME.items()
        if there in kept and kept[there] != _NOBODY_CHOSE.get(there)
    }
    if "daily_llm_budget_usd" in kept:
        chosen["dollars_a_day"] = _dollars(kept["daily_llm_budget_usd"])
    if "weekly_schedule" in kept:
        chosen["quiet_hours"] = week_of_parts(kept["weekly_schedule"])
    through = kept.get("llm_provider", kept.get("llm_mode"))
    if through in ("bedrock", "vertex", "direct"):
        chosen["claude_through"] = through
    if "llm_planner_mode" in kept or through == "rule_based":
        chosen["claude"] = (
            through != "rule_based"
            and kept.get("llm_planner_mode") == "external_redacted"
            and kept.get("external_context_enabled") is True
            and kept.get("llm_context_consent_revision") == terms
        )
        chosen["claude_terms"] = terms if chosen["claude"] else ""
    if any(kept.get(f"debug_{part}") for part in ("capture", "rppg", "state", "llm")):
        chosen["verbose"] = True
    return dict(_through_whom(chosen))


def _dollars(kept: object) -> float | None:
    """Up to 0.6 nothing at all meant that there was no limit."""

    try:
        amount = float(str(kept))
    except ValueError:
        return Chosen().dollars_a_day
    if amount != amount or amount in (float("inf"), float("-inf")):
        return Chosen().dollars_a_day
    return amount if amount > 0 else None


__all__ = ["Settings", "from_config", "from_older", "into_config"]
