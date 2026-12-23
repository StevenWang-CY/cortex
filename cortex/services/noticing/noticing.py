"""Asks every rule, says nothing twice, and writes down what is offered."""

from __future__ import annotations

from collections.abc import Sequence

from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, UIPlan
from cortex.services.noticing.look import LONGEST_GAP, Look
from cortex.services.noticing.rules import (
    HOUR,
    Adrift,
    HardGoing,
    HardProblem,
    Noticed,
    Rule,
    SameError,
    Scattered,
    Watching,
)

SILENCE = 4 * HOUR
"""After something was said, for this long nothing more about the same thing."""


class Noticing:
    """Look at the screen every few seconds, and ask what is worth saying.

    What is noticed stays noticed for as long as it is true. Whoever may not speak
    now asks again at the next look. Only what has been shown is over::

        noticed = noticing.look(look_at(context, at=now, idle=idle, goal=goal))
        if noticed and may_speak():
            show(as_plan(noticed))
            noticing.shown(noticed, now)
    """

    def __init__(self, rules: Sequence[Rule] | None = None) -> None:
        self._rules = (
            tuple(rules)
            if rules is not None
            else (SameError(), HardProblem(), Adrift(), Scattered())
        )
        self._last: float | None = None
        self._shown: dict[tuple[str, str], float] = {}

    def look(self, look: Look) -> Noticed | None:
        passed = 0.0 if self._last is None else look.at - self._last
        self._last = look.at
        if not 0.0 <= passed <= LONGEST_GAP:
            passed = 0.0
        # Every rule sees every look, also after one of them has found something.
        found = [noticed for rule in self._rules for noticed in rule.see(look, passed)]
        self._shown = {key: at for key, at in self._shown.items() if look.at - at < SILENCE}
        return next((noticed for noticed in found if self._key(noticed) not in self._shown), None)

    @property
    def hard(self) -> tuple[HardGoing, ...]:
        """What was hard going at the last look."""

        return tuple(
            one for rule in self._rules if isinstance(rule, Watching) for one in rule.hard
        )

    def shown(self, noticed: Noticed, at: float) -> None:
        self._shown[self._key(noticed)] = at

    @staticmethod
    def _key(noticed: Noticed) -> tuple[str, str]:
        return noticed.rule, noticed.about


def as_plan(noticed: Noticed) -> InterventionPlan:
    """The same as a plan that can be offered, agreed to and taken back."""

    return InterventionPlan(
        level="overlay_only",
        headline=noticed.headline,
        situation_summary=noticed.summary,
        primary_focus=noticed.step.label,
        micro_steps=[MicroStep.model_validate({"text": noticed.step.label})],
        ui_plan=UIPlan.model_validate({}),
        suggested_actions=[noticed.step.model_copy(deep=True)],
        causal_explanation=" ".join(noticed.reasons),
        metadata={"source": "rules", "rule": noticed.rule},
    )
