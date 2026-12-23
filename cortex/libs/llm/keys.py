"""The key of a provider: what it looks like, and where the one of this Mac is found.

A key that somebody has given to Cortex is in the Keychain, and goes before one in the
environment, which is there for those who develop. It is held only by whoever sends it: not
written to the environment, where every program that Cortex starts would find it, and not shown
by anything that prints an object.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol

from cortex.libs.config.settings import LLMConfig
from cortex.libs.utils import secrets
from cortex.libs.utils.secrets import KeychainSilent

logger = logging.getLogger(__name__)

_SHORTEST: Final = 20
"""A key is about a hundred letters long. Less than this is a copy that went wrong."""

Place = Literal["keychain", "environment"]


@dataclass(frozen=True, slots=True)
class Pass:
    """What is shown to a provider with one request."""

    secret: str = field(repr=False)
    project: str = ""
    """Google asks which project pays."""


class Opener(Protocol):
    """What opens a provider."""

    def show(self) -> Pass:
        """What to send now. It may have to ask somebody first, so call it in a thread."""


@dataclass(frozen=True, slots=True)
class Key:
    value: str = field(repr=False)
    found: Place

    def show(self) -> Pass:
        return Pass(self.value)


@dataclass(frozen=True, slots=True)
class Keys:
    """The keys of one provider."""

    service: str
    account: str
    """Under these two names it is in the Keychain."""
    variable: str
    """Under this name it may be in the environment."""
    begins: str = ""
    """How each of them begins, if the provider says so."""
    others: tuple[tuple[str, str], ...] = ()
    """What people take for one of them, as the beginning of a pattern, and what to tell them."""

    def find(self, config: LLMConfig) -> Key | None:
        """The key, or ``None`` if there is none.

        It may take some seconds, because macOS may ask the person first. Raises
        :class:`~cortex.libs.utils.secrets.KeychainSilent` if there may be one that cannot be
        read now.
        """

        silent: str | None = None
        if config.use_keychain:
            try:
                if kept := self._usable(secrets.read(self.service, self.account), "keychain"):
                    return kept
            except KeychainSilent as error:
                silent = str(error)
        if given := self._usable(os.environ.get(self.variable), "environment"):
            return given
        if silent is not None:
            raise KeychainSilent(silent)
        return None

    def why_not(self, pasted: str) -> str:
        """Why this cannot be a key, in words for whoever has pasted it. Nothing, if it may be
        one. What was pasted is never repeated."""

        text = pasted.strip()
        if not _is_one_word(text):
            return "A key has no spaces in it. Copy it again, from its first letter to its last."
        for pattern, why in self.others:
            if re.match(pattern, text):
                return why
        if not text.startswith(self.begins):
            begins = f"A key begins with {self.begins}."
            return f"{begins} Copy it again, from its first letter to its last."
        if len(text) < _SHORTEST:
            return "That is too short for a key. They have about a hundred letters."
        return ""

    def _usable(self, value: str | None, place: Place) -> Key | None:
        text = (value or "").strip()
        if not text:
            return None
        if not _is_one_word(text):
            # Sent in a header, it would break the request, and the error would repeat it.
            logger.warning("What is kept as a key in the %s cannot be one", place)
            return None
        return Key(text, place)


def _is_one_word(text: str) -> bool:
    return bool(text) and text.isascii() and text.isprintable() and " " not in text


__all__ = ["Key", "Keys", "Opener", "Pass", "Place"]
