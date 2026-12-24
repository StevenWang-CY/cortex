"""Through whom Claude is reached, and the words about what opens it. No Qt."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from cortex.libs.config.settings import TERMS
from cortex.libs.llm.keys import Keys
from cortex.libs.llm.providers import PROVIDERS, Provider
from cortex.services.llm_engine.client import KEYCHAIN_SILENT, NO_KEY, NO_PROJECT, READY

# Whoever switches Claude on agrees to TERMS. If Cortex asks for others by then, it says no, and nothing
# is sent.

FIRST: Final = next(iter(PROVIDERS.values()))
"""Through whom it goes as long as nobody has chosen."""


def provider_of(through: str) -> Provider:
    """A name that nobody knows here may come from a newer Cortex."""

    return next((provider for provider in PROVIDERS.values() if provider.id == through), FIRST)


# -- the code in sight --------------------------------------------------------

CODE: Final = "The code in sight"
ABOUT_CODE: Final = (
    "The lines around an error go along, and other errors there. Otherwise only the error goes."
)
"""The one thing that somebody can choose of what goes. It is the same row wherever it stands."""

# -- a key, or a sign-in ----------------------------------------------------

_FROM: Final[Mapping[str, str]] = {
    "direct": "From the Claude Console, for a single workspace. It stays in the Keychain of this Mac.",
    "bedrock": "From your Amazon account. It stays in the Keychain of this Mac.",
    "vertex": "Cortex uses the sign-in that Google’s command line keeps on this Mac.",
}
"""Where each of them has it."""
_AT_GOOGLE: Final[Mapping[str, str]] = {
    NO_KEY: "Sign in with “gcloud auth application-default login”, and come back.",
    NO_PROJECT: "Name one with “gcloud auth application-default set-quota-project”, and come back.",
}
_UNLOCK: Final = "Open Keychain Access, unlock “login” there, and try again."
_THERE: Final = "There is one in the Keychain."
_IN_THE_KEYCHAIN: Final[Mapping[str, str]] = {
    "works": "",
    "auth_error": "Paste another one here.",
    "workspace_missing": "Make one for a single workspace, and paste it here.",
}
"""By what came of the last request, or of the question whether it works. How it stands with that is
said at the top of the page."""
_NOT_IN_THIS_REGION: Final = (
    "It opens one region. Choose the one where you have made it, or paste another one here."
)
NOT_GOOD: Final = frozenset({"auth_error", "workspace_missing"})
"""With one of these the key opens nothing, and another one has to take its place."""


def whose(key: str) -> Provider:
    """Of whom a key has to be that somebody has pasted without saying so. Anthropic says how
    its keys begin, and Amazon does not."""

    return provider_of("direct" if key.startswith("sk-") else "bedrock")


def not_a_key(provider: Provider, pasted: str) -> str:
    """Why this cannot be one of theirs, in words for whoever has pasted it."""

    return provider.opens.why_not(pasted) if isinstance(provider.opens, Keys) else ""


def about_the_key(provider: Provider, there: bool | None, state: str = "", came: str = "") -> str:
    """What is known about it. ``there``: one is in the Keychain, or nobody has looked yet. ``state`` and
    ``came`` are those of a ``ClaudeView``, and empty as long as nobody knows."""

    if not provider.takes_a_key:
        return f"{_FROM[provider.id]} {_AT_GOOGLE.get(state, '')}".rstrip()
    if state == KEYCHAIN_SILENT or (there and state == NO_KEY):
        return _UNLOCK
    if there:
        if came == "auth_error" and provider.id == "bedrock":
            return _NOT_IN_THIS_REGION
        asked = "" if provider.tells_whether_a_key_works else " Whether it works shows with a request."
        return _IN_THE_KEYCHAIN.get(came, f"{_THERE}{asked}")
    if there is False and state == READY:
        return "Cortex has found one where it was started. If you paste one here, it takes that."
    tries = f" Cortex asks {provider.name} once whether it works."
    return _FROM[provider.id] + (tries if provider.tells_whether_a_key_works else "")


# -- money ------------------------------------------------------------------


def dollars(amount: float | None) -> str:
    """On a button: "$5", "$1.50", "None"."""

    if amount is None:
        return "None"
    return f"${amount:.0f}" if float(amount).is_integer() else f"${amount:.2f}"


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
    "ABOUT_CODE", "CODE", "FIRST", "KEYCHAIN_SILENT", "NOT_GOOD", "NO_KEY", "PROVIDERS", "REGIONS",
    "TERMS", "Provider", "about_the_key", "dollars", "not_a_key", "provider_of", "region", "whose",
]  # fmt: skip
