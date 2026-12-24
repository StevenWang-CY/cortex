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
from typing import Final, Protocol

from cortex.libs.config.settings import LLMConfig
from cortex.libs.utils import secrets
from cortex.libs.utils.secrets import KeychainSilent

logger = logging.getLogger(__name__)

_SHORTEST: Final = 80
"""A key has a hundred letters and more. Less than this is a part of one, or something else."""
_AGAIN: Final = "Copy it again, from its first letter to its last."
_NO_KEY: Final = (
    (
        r".*(\.\.\.|…)",
        "This is the short form from a list of keys. The whole key is shown only once, when it is"
        " made.",
    ),
    (r"[a-z][a-z0-9+.-]*://|arn:", "This is an address and no key."),
    (
        r"(export\s+)?[A-Z][A-Z0-9]*_[A-Z0-9_]*=",
        "This is a whole line. Paste only what stands behind the “=”.",
    ),
)
"""What people take for a key of whomever, as the beginning of a pattern, and what to tell them."""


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
    letters: str
    """Of what they are made, as a class in a pattern."""
    begins: str = ""
    """How each of them begins, if the provider says so."""
    others: tuple[tuple[str, str], ...] = ()
    """What people take for one of these, as the beginning of a pattern, and what to tell them."""

    def find(self, config: LLMConfig) -> Key | None:
        """The key, or ``None`` if there is none.

        It may take some seconds, because macOS may ask the person first. Raises
        :class:`~cortex.libs.utils.secrets.KeychainSilent` if there may be one that cannot be
        read now.
        """

        silent: str | None = None
        if config.use_keychain:
            try:
                if kept := _usable(secrets.read(self.service, self.account), "Keychain"):
                    return kept
            except KeychainSilent as error:
                silent = str(error)
        if given := _usable(os.environ.get(self.variable), "environment"):
            return given
        if silent is not None:
            raise KeychainSilent(silent)
        return None

    def why_not(self, pasted: str) -> str:
        """Why this cannot be a key, in words for whoever has pasted it. Nothing, if it may be
        one. What was pasted is never repeated."""

        text = pasted.strip()
        if not text:
            return "Nothing was pasted."
        for pattern, why in _NO_KEY + self.others:
            if re.match(pattern, text):
                return why
        if any(char.isspace() for char in text):
            return f"A key has no spaces in it. {_AGAIN}"
        if not re.fullmatch(f"[{self.letters}]+", text):
            return f"There is something in it that no key has. {_AGAIN}"
        if not text.startswith(self.begins):
            return f"A key begins with {self.begins}. {_AGAIN}"
        if len(text) < _SHORTEST:
            return "That is too short for a key. They have more than a hundred letters."
        if self.begins and text.count(self.begins) > 1:
            return "This is more than one key."
        return ""


def _usable(value: str | None, where: str) -> Key | None:
    text = (value or "").strip()
    if not text:
        return None
    if not text.isascii() or not text.isprintable() or " " in text:
        # Sent in a header, it would break the request, and the error would repeat it.
        logger.warning("What is kept as a key in the %s cannot be one", where)
        return None
    return Key(text)


__all__ = ["Key", "Keys", "Opener", "Pass"]
