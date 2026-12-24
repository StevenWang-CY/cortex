"""Who Claude is reached through, what it costs, and what there is to say about that."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from cortex.libs.llm.keys import Keys
from cortex.libs.llm.providers import PROVIDERS, Provider
from cortex.libs.schemas.privacy import CONTEXT_DISCLOSURE_REVISION as TERMS
from cortex.services.llm_engine.client import TRANSPORT_CREDENTIALS_MISSING as NO_KEY
from cortex.services.llm_engine.client import TRANSPORT_KEYCHAIN_SILENT as LOCKED
from cortex.services.llm_engine.client import TRANSPORT_PROJECT_MISSING as NO_PROJECT
from cortex.services.llm_engine.client import TRANSPORT_READY as READY

LACKS: Final = frozenset({NO_KEY, LOCKED, NO_PROJECT})
"""What Cortex may say of itself instead of ``READY``. Anything else says nothing about that."""

# Whoever switches Claude on agrees to these terms. If Cortex asks for others by then, it
# says no, and nothing is sent.

FIRST: Final = next(iter(PROVIDERS.values()))
"""Through whom it goes as long as nobody has chosen."""


def provider_of(through: str) -> Provider:
    """A name that nobody knows here may come from a newer Cortex."""

    return next((provider for provider in PROVIDERS.values() if provider.id == through), FIRST)


# -- a key, or a sign-in ----------------------------------------------------

_FROM: Final[Mapping[str, str]] = {
    "direct": "From the Claude Console, under “API keys”. Make it for a single workspace. It stays in"
    " the Keychain of this Mac.",
    "bedrock": "From your Amazon account. It stays in the Keychain of this Mac.",
    "vertex": "Cortex uses the sign-in that Google’s command line keeps on this Mac.",
}
"""Where each of them has it."""
_AT_GOOGLE: Final[Mapping[str, str]] = {
    NO_KEY: "Sign in with “gcloud auth application-default login”, and come back.",
    NO_PROJECT: (
        "Google asks which project pays. Name it with “gcloud auth application-default"
        " set-quota-project”, and come back."
    ),
}
_UNLOCK: Final = "Open Keychain Access, unlock “login” there, and try again."
_IN_THE_KEYCHAIN: Final[Mapping[str, str]] = {
    "works": "There is one in the Keychain, and it works.",
    "refused": "There is one in the Keychain, and {name} does not take it. Paste another one here.",
    "workspace_missing": "There is one in the Keychain, and it is for a whole organization. Make one"
    " for a single workspace, and paste that here.",
    "account_limit": "There is one in the Keychain. The account behind it has no money left, or has"
    " reached a limit of its own.",
    "no_answer": "There is one in the Keychain. {name} could not be asked whether it works.",
}
"""By what whoever it is for has said to it."""
_NOT_IN_THIS_REGION: Final = (
    "There is one in the Keychain, and Amazon does not take it in this region. Choose the one where you"
    " have made it, or paste another one here."
)
NOT_GOOD: Final = frozenset({"refused", "workspace_missing"})
"""With one of these answers the key opens nothing, and another one has to take its place."""


def whose(key: str) -> Provider:
    """Of whom a key has to be that somebody has pasted without saying so. Anthropic says how
    its keys begin, and Amazon does not."""

    return provider_of("direct" if key.startswith("sk-") else "bedrock")


def not_a_key(provider: Provider, pasted: str) -> str:
    """Why this cannot be one of theirs, in words for whoever has pasted it."""

    return provider.opens.why_not(pasted) if isinstance(provider.opens, Keys) else ""


def needs(provider: Provider) -> str:
    """What opens it."""

    return "key" if provider.takes_a_key else "sign-in"


def about_the_key(provider: Provider, there: bool | None, state: str, answer: str = "") -> str:
    """What is known about it. ``there``: one is in the Keychain, or nobody has looked yet.
    ``state`` and ``answer``: of :class:`Facts`."""

    where = _FROM.get(provider.id, "")
    if not provider.takes_a_key:
        return f"{where} {_AT_GOOGLE.get(state, '')}".rstrip()
    if there:
        if state in LACKS:
            return f"There is one in the Keychain, but Cortex can’t get at it. {_UNLOCK}"
        if answer == "refused" and provider.id == "bedrock":
            return _NOT_IN_THIS_REGION
        nobody_asked = "There is one in the Keychain. Whether it is good shows with the first request."
        return _IN_THE_KEYCHAIN.get(answer, nobody_asked).format(name=provider.name)
    if state == LOCKED:
        return f"The Keychain does not say whether there is one. {_UNLOCK}"
    if there is False and state == READY:
        where = "Cortex has found one where it was started. If you paste one here, it takes that."
    if provider.tells_whether_a_key_works:
        where += f" Cortex then asks {provider.name} once whether it works. Nothing but the key goes along."
    return where


# -- money ------------------------------------------------------------------


def dollars(amount: float | None) -> str:
    """On a button: "$5", "$1.50", "None"."""

    if amount is None:
        return "None"
    return f"${amount:.0f}" if float(amount).is_integer() else f"${amount:.2f}"


@dataclass(frozen=True, slots=True)
class Money:
    """Of any 24 hours. An unknown sum is not said to be nothing."""

    spent: float | None = None
    limit: float | None = None
    fits: bool | None = None
    """Whether one more request finds room below the limit. Cortex sets the most it can cost
    aside before it sends one, so there may be none before the limit is reached."""

    @property
    def is_used_up(self) -> bool:
        if self.limit is None or self.spent is None:
            return False
        return self.fits is False or self.spent >= self.limit

    @property
    def line(self) -> str:
        """How much of the limit is gone."""

        if self.limit is None:
            return "" if self.spent is None else f"{_sum(self.spent)} in the last 24 hours."
        if self.spent is None:
            return "In any 24 hours."
        if self.spent >= self.limit:
            return (
                "In any 24 hours. It is reached, so Cortex writes by itself until some of it is a day"
                " old."
            )
        if self.is_used_up:
            return (
                f"In any 24 hours. {_sum(self.spent)}, and one more request might cost more than is"
                " left."
            )
        return f"In any 24 hours. {_sum(self.spent)}."


def _sum(amount: float) -> str:
    if amount <= 0:
        return "Nothing was spent"
    return "Less than a cent was spent" if amount < 0.01 else f"{dollars(round(amount, 2))} was spent"


# -- the first line ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Facts:
    on: bool = False
    provider: Provider = FIRST
    there: bool | None = None
    """A key is in the Keychain. ``None`` as long as nobody has looked."""
    state: str = ""
    """``READY`` if it could be asked now, or one of ``LACKS``. Empty as long as nobody knows."""
    answer: str = ""
    """What whoever the key is for has said to it last: ``works``, one of ``NOT_GOOD``,
    ``account_limit`` or ``no_answer``. With anything else nobody knows, because nobody could be
    asked."""
    money: Money = Money()
    ahead: bool = False
    """It is asked without showing each request first."""


OFF: Final = (
    "Cortex notices what happens, and writes each suggestion on this Mac. With a key of yours"
    " Claude can write a better one. You read each request before it goes, unless you say that such"
    " ones may go ahead."
)
ON: Final = (
    "Cortex notices, and decides when to speak. Claude can write a better suggestion about what it"
    " has noticed. Nothing of yours goes to it that you have not read and sent yourself."
)
AHEAD: Final = (
    "Cortex notices, and decides when to speak. Then it asks Claude, and you don’t see the request"
    " first. If there is no good answer within eight seconds, Cortex writes by itself."
)


def first_line(facts: Facts) -> tuple[str, str]:
    """What holds, and what it means."""

    if not facts.on:
        return "Cortex writes by itself.", OFF
    if facts.state == LOCKED or (facts.state == NO_KEY and facts.there):
        return "Cortex can’t get at the key.", "Until it can, it writes by itself."
    if facts.state in LACKS:
        what = "project at Google" if facts.state == NO_PROJECT else needs(facts.provider)
        return f"Claude needs a {what}.", "Until there is one, Cortex writes by itself."
    if facts.answer == "workspace_missing":
        return (
            "The key is for a whole organization.",
            "Until there is one for a single workspace, Cortex writes by itself.",
        )
    if facts.answer == "refused":
        return (
            f"{facts.provider.name} does not take the key.",
            "Until there is one that works, Cortex writes by itself.",
        )
    if facts.answer == "account_limit":
        return (
            f"The account at {facts.provider.name} is at its limit.",
            "Until there is room again, Cortex writes by itself.",
        )
    if facts.money.is_used_up:
        return "Claude is at its limit.", "Until there is room again, Cortex writes by itself."
    if facts.state != READY:
        return "Claude is switched on.", AHEAD if facts.ahead else ON
    if facts.ahead:
        return "Claude writes each suggestion.", AHEAD
    return "Claude writes when you ask it.", ON


# -- where Amazon is asked ----------------------------------------------------

_REGIONS: Final[Mapping[str, str]] = {
    "us-east-1": "Virginia", "us-east-2": "Ohio", "us-west-2": "Oregon", "eu-west-1": "Ireland",
    "eu-central-1": "Frankfurt", "ap-south-1": "Mumbai", "ap-southeast-1": "Singapore",
    "ap-southeast-2": "Sydney", "ap-northeast-1": "Tokyo", "sa-east-1": "São Paulo",
}
"""Those from which most people ask. Whoever needs another one can set it where they start Cortex."""


def region(name: str) -> str:
    """"Ohio, us-east-2"."""

    return f"{_REGIONS[name]}, {name}" if name in _REGIONS else name


REGIONS: Final = tuple((region(name), name) for name in _REGIONS)


__all__ = [
    "AHEAD", "FIRST", "LACKS", "LOCKED", "NOT_GOOD", "NO_KEY", "NO_PROJECT", "OFF", "ON", "PROVIDERS",
    "READY", "REGIONS", "TERMS",
    "Facts", "Money", "Provider", "about_the_key", "dollars", "first_line", "needs", "not_a_key",
    "provider_of", "region", "whose",
]
