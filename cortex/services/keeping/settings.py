"""What the person has chosen, kept by the daemon.

Only what somebody chose is written down. Whatever they never touched follows the
configuration, also when an update brings a better default. A change holds as soon as it is
made, and one that cannot hold is refused by name, without a word about the others.

That Claude may be asked without showing each request first is no choice among others. It is said
to an example, and it is over as soon as it would cover something else than that.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import TypeAdapter, ValidationError

from cortex.libs.config.settings import CortexConfig, LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.ports.store import Store
from cortex.libs.schemas.privacy import Standing
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.keeping.week import week_of, week_of_parts
from cortex.services.llm_engine.standing import holds_for

logger = logging.getLogger(__name__)

NO_SUCH = "There is no such setting"
OTHER_TERMS = "What may be sent has changed since. Read it again first"
READ_ONE_FIRST = "This is said to a request that you have read"
SWITCH_ON_FIRST = "Claude is switched off"


@dataclass(frozen=True, slots=True)
class Over:
    """Somebody had said that Claude may go ahead, and it ended without them."""

    why: str
    """As :func:`~cortex.services.llm_engine.standing.holds_for` says it."""
    was_for: str
    """Who was to get the requests."""
    instead: str
    """Who would get them now."""


class Settings:
    """Keeps them. ``changed`` hears at once the names of what holds now and did not before, for
    whoever goes by it. ``kept`` is called when it is on the disk, or when it is certain that it
    cannot be: whoever tells somebody of it waits for that."""

    def __init__(
        self,
        store: Store,
        config: CortexConfig,
        changed: Callable[[frozenset[str]], None],
        kept: Callable[[], None] = lambda: None,
    ) -> None:
        self._terms = config.llm.privacy.required_consent_revision
        self._claude = config.llm
        self._defaults = from_config(config)
        self._changed = changed
        self._kept = kept
        self._record = Record(store, "settings", self._to_write)
        self._chosen: dict[str, Any] = {}
        self._now = self._defaults
        self.nothing_chosen = True
        """Nobody has ever chosen anything here. An older window may know better."""
        self.over: Over | None = None
        """Why each request is shown first again, although somebody had said otherwise."""

    @property
    def now(self) -> Chosen:
        """What holds."""

        return self._now

    @property
    def written(self) -> bool:
        """Whether it still does after a restart."""

        return self._record.written

    async def load(self) -> None:
        kept = await self._record.read()
        self.nothing_chosen = not kept
        self.over = _over(kept.get("over"))
        chosen = _through_whom(kept.get("chosen", {}))
        for name, why in self._take(chosen).items():
            logger.warning("The setting %s from an earlier version does not hold: %s", name, why)
        if chosen.get("claude_ahead") and self._now.claude_ahead is None:
            # An update has ended it. It would come back if another one changed that back.
            await self.write_down()

    async def change(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        """Take what can hold. Returns what cannot, and why not."""

        refused = self.take(wanted)
        await self.write_down()
        return refused

    def take(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        """The same at once. Whoever calls this has it written down."""

        wanted, refused = dict(wanted), {}
        if wanted.get("claude_ahead") is not None:
            del wanted["claude_ahead"]
            refused["claude_ahead"] = READ_ONE_FIRST
        if wanted.get("claude"):
            # They have agreed to whoever stands there now. Another default is no yes to another.
            wanted = {"claude_through": self._now.claude_through, **wanted}
        return refused | self._choose(wanted)

    async def go_ahead(self, standing: Standing) -> dict[str, str]:
        """Somebody has read an example, and says that Claude may be asked for such things from
        now on without showing them first."""

        if not self._now.claude:
            return {"claude_ahead": SWITCH_ON_FIRST}
        refused = self._choose({"claude_ahead": standing.model_dump(mode="json")})
        await self.write_down()
        if self._now.claude_ahead is None:
            # It was for somebody else, and that had changed while they read.
            refused["claude_ahead"] = READ_ONE_FIRST
        return refused

    def _choose(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        if wanted.keys() & {"claude", "claude_ahead"}:
            # They have just decided about it themselves.
            self.over = None
        refused = self._take(wanted)
        self.nothing_chosen = False
        return refused

    async def write_down(self) -> None:
        await self._record.write()
        self._kept()

    async def take_over(self, older: Mapping[str, Any]) -> None:
        """What a window up to 0.6 kept by itself. It counts only if nobody chose here yet."""

        if self.nothing_chosen:
            await self.change(from_older(older, self._terms))

    def _take(self, wanted: Mapping[str, Any]) -> dict[str, str]:
        before, refused = self._now, {}
        for asked, wish in wanted.items():
            if asked not in Chosen.model_fields:
                refused[asked] = NO_SUCH
                continue
            name, value = _as_kept(asked, wish)
            try:
                Chosen.model_validate({**self._now.model_dump(), name: value})
            except ValidationError as error:
                refused[asked] = error.errors()[0]["msg"]
                continue
            self._chosen[name] = value
            self._now = self._with_defaults()
        if self._now.claude and self._now.claude_terms != self._terms:
            # Somebody agreed to other terms. That is no yes to these.
            self._chosen["claude"] = False
            self._now = self._with_defaults()
            if "claude" in wanted:
                refused["claude"] = OTHER_TERMS
        self._end_what_does_not_hold()
        self._tell(before)
        return refused

    def _end_what_does_not_hold(self) -> None:
        """Whoever has said "Go ahead" to one thing has not said it to another. It does not come
        back by itself either, when everything is as it was."""

        standing = self._now.claude_ahead
        if standing is None:
            return
        now = claude_as_chosen(self._now, self._claude)
        if why := holds_for(standing, now):
            self.over = Over(why, standing.receiver, route(now).receiver)
        elif self._now.claude:
            return
        self._chosen["claude_ahead"] = None
        self._now = self._with_defaults()

    def _to_write(self) -> dict[str, Any]:
        over = {} if self.over is None else {"over": asdict(self.over)}
        return {"chosen": self._chosen, **over}

    def _with_defaults(self) -> Chosen:
        return Chosen.model_validate({**self._defaults.model_dump(), **self._chosen})

    def _tell(self, before: Chosen) -> None:
        names = Chosen.model_fields
        other = frozenset(n for n in names if getattr(before, n) != getattr(self._now, n))
        if other:
            self._changed(other)


def _as_kept(name: str, value: Any) -> tuple[str, Any]:
    """The setting that somebody means, and its value as it is written down."""

    return name, week_of(value) if name == "quiet_hours" else value


def _through_whom(chosen: Mapping[str, Any]) -> Mapping[str, Any]:
    """There was only Bedrock at first, and nobody wrote down that it was theirs."""

    return {"claude_through": "bedrock", **chosen} if chosen.get("claude") else chosen


def _over(kept: object) -> Over | None:
    try:
        return TypeAdapter(Over | None).validate_python(kept)
    except ValidationError:
        return None


# -- the configuration ------------------------------------------------------


def from_config(config: CortexConfig) -> Chosen:
    """What holds if nobody has chosen anything."""

    speaking, claude = config.intervention, config.llm
    return Chosen.model_validate(
        {
            "execution_mode": speaking.execution_mode,
            "suggestions_an_hour": speaking.max_interventions_per_hour,
            "offer_breaks": speaking.offer_breaks,
            "break_after_minutes": speaking.break_after_minutes,
            "claude": claude.privacy.external_transport_enabled,
            "claude_terms": claude.privacy.consent_revision,
            "claude_through": claude.provider,
            "bedrock_region": claude.bedrock.aws_region,
            "dollars_a_day": claude.daily_cost_budget_usd,
        }
    )


def claude_as_chosen(settings: Chosen, base: LLMConfig) -> LLMConfig:
    """How Claude is asked now. Whatever nobody can choose stands in ``base``, which stays as it
    is."""

    region = {"aws_region": settings.bedrock_region}
    agreed = {
        "planner_mode": "external_redacted" if settings.claude else "no_llm",
        "external_context_enabled": settings.claude,
        "consent_revision": settings.claude_terms if settings.claude else "",
    }
    return base.model_copy(
        update={
            "provider": settings.claude_through,
            "bedrock": base.bedrock.model_copy(update=region),
            "daily_cost_budget_usd": settings.dollars_a_day,
            "privacy": base.privacy.model_copy(update=agreed),
        }
    )


# -- what windows up to 0.6 kept --------------------------------------------

_SAME = {
    "interventions_enabled": "suggestions",
    "input_telemetry_enabled": "keyboard_and_mouse",
}


def from_older(kept: Mapping[str, Any], terms: str) -> dict[str, Any]:
    """The same choices under the names they have here.

    A pause is not among them: the daemon kept that itself. Neither is what no longer
    exists, such as a level of sensitivity or a camera that is open all day.
    """

    chosen = {here: kept[there] for there, here in _SAME.items() if there in kept}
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


__all__ = ["Over", "Settings", "claude_as_chosen", "from_config", "from_older"]
