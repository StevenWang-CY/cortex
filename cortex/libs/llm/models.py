"""The models Cortex can ask, and what they cost.

A price is in dollars for a million tokens, which is the same number in millionths of a dollar
for one of them. It is Anthropic's own list ("Pricing" on platform.claude.com), and it holds
everywhere. Whoever keeps a request in one part of the world asks for a share more, and that
stands with the provider.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from cortex.libs.config.settings import LogicalModelId


@dataclass(frozen=True, slots=True)
class Model:
    name: str
    """For a person."""
    asked: float
    answered: float
    """What it thinks counts as answered."""
    from_cache: float
    """For what was asked and is still there from a moment ago. It is not the same share of the
    price for every model."""


MODELS: Final[Mapping[LogicalModelId, Model]] = MappingProxyType(
    {
        "claude-sonnet-5-6": Model("Claude Sonnet 5.6", 2.00, 10.00, 0.10),
        "claude-opus-5-6": Model("Claude Opus 5.6", 4.00, 20.00, 0.20),
        # For requests of up to 100,000 tokens. Cortex sends none that is half as long.
        "claude-haiku-5-5": Model("Claude Haiku 5.5", 0.10, 0.50, 0.01),
    }
)

INTO_CACHE: Final = 1.25
"""What is written into the cache for five minutes costs so many times what it costs to be
asked. Cortex asks too seldom to have anything kept. If a provider does so by itself, it is paid
for like this."""


@dataclass(frozen=True, slots=True)
class Used:
    """The tokens of one call, as the answer counts them."""

    asked: int
    answered: int
    from_cache: int = 0
    into_cache: int = 0


def cost(model: LogicalModelId, used: Used, *, share: float = 1.0) -> int:
    """In millionths of a dollar, rounded up. ``share`` is what a provider takes of the price."""

    price = MODELS[model]
    micros = (
        price.asked * (used.asked + INTO_CACHE * used.into_cache)
        + price.from_cache * used.from_cache
        + price.answered * used.answered
    )
    return math.ceil(round(share * micros, 6))


__all__ = ["INTO_CACHE", "MODELS", "Model", "Used", "cost"]
