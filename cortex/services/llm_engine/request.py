"""One request, as it leaves this Mac, and what it can cost.

It is the same for every model and every provider but for the name of the model: Cortex's own
instructions, the words, the form of the answer, and that Claude should not think for long.
Nothing else is in it. Current models refuse sampling parameters, and Claude has no tools here.
"""

from __future__ import annotations

import json
from typing import Any, Final

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.models import Used, cost
from cortex.libs.llm.providers import Route, route
from cortex.libs.ports.spending import Spent
from cortex.services.llm_engine.plan_draft import structured_output_schema
from cortex.services.llm_engine.prompts import SYSTEM_PROMPT

LONGEST_ANSWER: Final = 4_096
"""Tokens, for what Claude thinks and what it writes together."""
_USUAL: Final = 8_000
"""Bytes of words: everything is ticked, with a page of code and thirty tabs."""
_ADDED: Final = 500
"""Tokens that a provider puts around a request by itself when the answer has to have a form."""


def request_for(way: Route, words: str) -> dict[str, Any]:
    """The body of a request with exactly these words."""

    return {
        "model": way.model_there,
        "max_tokens": LONGEST_ANSWER,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": words}],
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": structured_output_schema()},
        },
    }


def costs_at_most(config: LLMConfig, words: str | None = None) -> int:
    """What a request with these words can cost, in millionths of a dollar. Without words: one of
    the usual size.

    So much is set aside before it goes, so much has to be left for another one, and so much is
    counted if nobody can say what it has cost. No token is shorter than a byte, so that the limit
    holds whatever is in the words.
    """

    size = _USUAL if words is None else len(words.encode())
    own = len(SYSTEM_PROMPT.encode()) + len(json.dumps(structured_output_schema()))
    way = route(config)
    return cost(way.model, Used(own + size + _ADDED, LONGEST_ANSWER), share=way.place.share)


def one_more_fits(spent: Spent, config: LLMConfig) -> bool:
    """Whether another request of the usual size can be paid."""

    return spent.limit is None or spent.micros + costs_at_most(config) <= spent.limit


__all__ = ["LONGEST_ANSWER", "costs_at_most", "one_more_fits", "request_for"]
