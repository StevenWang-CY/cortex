"""The permission to ask Claude without showing each request first, as a value.

Somebody gives it to an example, and it is exactly as large as that: with or without the code in sight,
as the list defined it then, for whoever was to get it, who was to keep it for so many days at most.
Whoever has read "in the United States" has not agreed to "wherever there is room". If it would have
to cover more now, it is over, and it does not come back when that is changed back
(:mod:`cortex.services.keeping.settings` sees to it).

Whether something may go at this very moment depends on the day as well. :class:`Ahead` knows whom
to ask about that, and is asked right before anything leaves.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.schemas.privacy import Standing
from cortex.services.llm_engine.cleaning import LIST

OTHER_TERMS: Final = "other_terms"
WITH_THE_CODE: Final = "with_the_code"
ANOTHER_RECEIVER: Final = "another_receiver"
KEPT_LONGER: Final = "kept_longer"
PAUSED: Final = "paused"
OTHERS_CAN_SEE: Final = "others_can_see"


def given(config: LLMConfig, *, code: bool, at: int) -> Standing:
    """Somebody has an example of what would go with these settings in front of them, and says "Go
    ahead"."""

    way = route(config)
    return Standing(given_at=at, code=code, revision=LIST, receiver=way.receiver, days=way.days)


def holds_for(standing: Standing, config: LLMConfig, *, code: bool) -> str:
    """Nothing, if it covers what would be done with these settings, or in a word why it does not."""

    way = route(config)
    if standing.revision != LIST:
        return OTHER_TERMS
    if standing.receiver != way.receiver:
        return ANOTHER_RECEIVER
    if way.days > standing.days:
        return KEPT_LONGER
    return WITH_THE_CODE if code and not standing.code else ""


@dataclass(frozen=True, slots=True)
class Ahead:
    """Whom to ask before anything goes that nobody has read."""

    standing: Callable[[], Standing | None]
    """What somebody has said "Go ahead" to, if they have."""
    in_the_way: Callable[[], str]
    """In a word why nothing may go at this moment although they have: :data:`PAUSED` or
    :data:`OTHERS_CAN_SEE`."""

    def why_not(self, standing: Standing, config: LLMConfig, *, code: bool) -> str:
        """Why what was made for this permission must not go now. Empty: it may."""

        if self.standing() != standing:
            # They have taken it back, or have given another one.
            return "broken_off"
        return holds_for(standing, config, code=code) or self.in_the_way()


__all__ = [
    "ANOTHER_RECEIVER", "KEPT_LONGER", "OTHERS_CAN_SEE", "OTHER_TERMS", "PAUSED", "WITH_THE_CODE",
    "Ahead", "Standing", "given", "holds_for",
]  # fmt: skip
