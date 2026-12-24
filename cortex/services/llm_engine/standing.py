"""The permission to ask Claude without showing each request first, as a value.

Somebody gives it to an example, and it is exactly as large as that: the kinds of things that were in
it, the list that says what belongs to each kind, and who was to get it. Whoever has read "in the
United States" has not agreed to "wherever there is room". If one of these is another now, the
permission is over, and it does not come back when that is changed back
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
from cortex.libs.schemas.privacy import ContextPreviewResponse, Standing

OTHER_TERMS: Final = "other_terms"
ANOTHER_RECEIVER: Final = "another_receiver"
NOTHING_NOTICED: Final = "nothing_noticed"
PAUSED: Final = "paused"
OTHERS_CAN_SEE: Final = "others_can_see"


def given(example: ContextPreviewResponse, *, at: int) -> Standing:
    """Somebody has this request in front of them, and says "Go ahead".

    Raises ``ValueError`` if there is a note in it, or nothing of what was noticed: without that
    there is nothing to ask Claude about.
    """

    if not example.selection.noticed:
        raise ValueError("Without what was noticed there is nothing to ask about")
    return Standing(
        given_at=at, kinds=example.selection, revision=example.disclosure_revision,
        receiver=example.retention.destination,
    )  # fmt: skip


def holds_for(standing: Standing, config: LLMConfig) -> str:
    """Nothing, if it covers what would be done with these settings, or in a word why it does not."""

    if standing.revision != config.privacy.required_consent_revision:
        return OTHER_TERMS
    if standing.receiver != route(config).receiver:
        return ANOTHER_RECEIVER
    return ""


@dataclass(frozen=True, slots=True)
class Ahead:
    """Whom to ask before anything goes that nobody has read."""

    standing: Callable[[], Standing | None]
    """What somebody has said "Go ahead" to, if they have."""
    in_the_way: Callable[[], str]
    """In a word why nothing may go at this moment although they have: :data:`PAUSED` or
    :data:`OTHERS_CAN_SEE`."""

    def why_not(self, standing: Standing, config: LLMConfig) -> str:
        """Why what was made for this permission must not go now. Empty: it may."""

        if self.standing() != standing:
            # They have taken it back, or have given another one.
            return "broken_off"
        noticed = "" if standing.kinds.noticed else NOTHING_NOTICED
        return holds_for(standing, config) or noticed or self.in_the_way()


__all__ = [
    "ANOTHER_RECEIVER", "NOTHING_NOTICED", "OTHERS_CAN_SEE", "OTHER_TERMS", "PAUSED", "Ahead",
    "Standing", "given", "holds_for",
]  # fmt: skip
