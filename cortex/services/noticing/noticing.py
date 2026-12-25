"""Asks the rules, and writes down what is offered."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator

from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, UIPlan
from cortex.services.noticing.look import LONGEST_GAP, Look
from cortex.services.noticing.rules import (
    Adrift,
    HardGoing,
    HardProblem,
    Noticed,
    Rule,
    SameError,
    Scattered,
    Watching,
)

RULES: tuple[type[Rule], ...] = (SameError, HardProblem, Adrift, Scattered)
"""The most important first."""


class Noticing:
    """Look at the screen every few seconds, and ask what is worth saying.

    What is noticed stays noticed for as long as it is true. Whoever may not speak
    now asks again at the next look::

        noticed = noticing.look(look_at(context, at=now, idle=idle, goal=goal))
        if noticed and may_speak():
            show(as_plan(noticed))

    ``off`` names the rules that somebody has switched off, and ``may_say`` knows what was said
    already. A rule that is off is not asked, and begins anew once it is on again. Only one that
    also knows what is hard going is asked for that all the same.
    """

    def __init__(
        self,
        *,
        off: Callable[[], Collection[str]] = tuple,
        may_say: Callable[[Noticed], bool] = lambda noticed: True,
    ) -> None:
        self._off = off
        self._may_say = may_say
        self._rules: dict[type[Rule], Rule] = {}
        self._last: float | None = None

    def look(self, look: Look) -> Noticed | None:
        passed = 0.0 if self._last is None else look.at - self._last
        self._last = look.at
        if not 0.0 <= passed <= LONGEST_GAP:
            passed = 0.0
        # Every rule sees every look, also after one of them has found something.
        found = [noticed for rule in self._asked() for noticed in rule.see(look, passed)]
        off = self._off()
        return next(
            (noticed for noticed in found if noticed.rule not in off and self._may_say(noticed)), None
        )

    def forget(self) -> None:
        """Everything was erased. Every rule begins anew, and knows of nothing it has seen."""

        self._rules.clear()
        self._last = None

    @property
    def hard(self) -> tuple[HardGoing, ...]:
        """What was hard going at the last look."""

        rules = self._rules.values()
        return tuple(one for rule in rules if isinstance(rule, Watching) for one in rule.hard)

    def _asked(self) -> Iterator[Rule]:
        off = self._off()
        for make in RULES:
            rule = self._rules.get(make) or make()
            if rule.name in off and not isinstance(rule, Watching):
                self._rules.pop(make, None)
                continue
            self._rules[make] = rule
            yield rule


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
        causal_explanation=" ".join((*noticed.reasons, noticed.why_step)).strip(),
        metadata={"source": "rules", "rule": noticed.rule},
    )
