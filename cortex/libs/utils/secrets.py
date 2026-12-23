"""A secret of the person, in the Keychain of this Mac: read it, keep it, forget it.

macOS may ask the person before it answers, and somebody has to be there to answer that. So each
question is asked in a thread of its own, and whoever wants to know waits only for so long. What
the Keychain does not say is never taken for "there is none".

A home that somebody has made up for a trial has no Keychain, and nothing is written there. macOS
would put "Keychain Not Found" in front of whoever sits at this Mac, and the button under it takes
all their passwords away.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

_WITHIN: Final = 5.0
"""Seconds. Without a person in between, the Keychain answers in a few hundredths of one."""
_SIGNS_OF_ONE: Final = ("Keychains/login.keychain-db", "Preferences/com.apple.security.plist")
"""In the Library of a home: the usual Keychain, or the note that another one is in use."""


class KeychainSilent(Exception):
    """It did not answer in time, or it refused to. Nobody knows what is in it."""


def read(service: str, account: str, *, within: float = _WITHIN) -> str | None:
    """The secret under these names, or ``None`` if there is none."""

    found: str | None = _ask(lambda keychain: keychain.get_password(service, account), within)
    return found or None


def keep(service: str, account: str, secret: str, *, within: float = _WITHIN) -> None:
    """Put it there, in place of the one before. If this raises, it may still get there later:
    as soon as the person has answered whatever macOS asks them."""

    def put(keychain: Any) -> None:
        if not _is_there_one():
            raise FileNotFoundError("this home has no Keychain")
        keychain.set_password(service, account, secret)

    _ask(put, within)


def forget(service: str, account: str, *, within: float = _WITHIN) -> None:
    """Take it away. It is no mistake if there is none."""

    def take_away(keychain: Any) -> None:
        from keyring.backends.macOS import api
        from keyring.errors import PasswordDeleteError

        if not _is_there_one():
            return
        try:
            keychain.delete_password(service, account)
        except PasswordDeleteError as error:
            if not isinstance(error.__cause__, api.NotFound):
                raise

    _ask(take_away, within)


def _is_there_one() -> bool:
    library = Path.home() / "Library"
    return any((library / sign).exists() for sign in _SIGNS_OF_ONE)


def _ask(question: Callable[[Any], Any], within: float) -> Any:
    answer: list[Any] = []
    trouble: list[str] = []

    def ask() -> None:
        try:
            # This one and no other: a file of the person's could name a store that is no
            # Keychain. To load it takes a moment, which counts for the time as well.
            from keyring.backends import macOS

            store: Any = macOS
            answer.append(question(store.Keyring()))
        except Exception as error:
            trouble.append(type(error).__name__)

    asking = threading.Thread(target=ask, name="cortex-keychain", daemon=True)
    asking.start()
    asking.join(within)
    if not answer:
        raise KeychainSilent(trouble[0] if trouble else f"no answer within {within:g} seconds")
    return answer[0]


# -- the older names --------------------------------------------------------


def get_password_safe(service: str, username: str, timeout: float = _WITHIN) -> str | None:
    """As :func:`read`, for whoever does not tell "none" from "no answer"."""

    try:
        return read(service, username, within=timeout)
    except KeychainSilent:
        return None


def set_password_safe(
    service: str, account: str, password: str, *, timeout: float = _WITHIN
) -> bool:
    """As :func:`keep`. Says whether it is there."""

    try:
        keep(service, account, password, within=timeout)
    except KeychainSilent:
        return False
    return True


__all__ = [
    "KeychainSilent", "forget", "get_password_safe", "keep", "read", "set_password_safe",
]  # fmt: skip
