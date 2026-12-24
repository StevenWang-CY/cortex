"""A secret of the person, in the Keychain of this Mac: read it, keep it, forget it.

macOS may ask the person before it answers, and they may need longer than anybody here waits. So
each question is asked in a thread of its own, and goes on when nobody waits for it any more.
What the Keychain does not say is never taken for "there is none".

*   **One question at a time about each secret,** in the order in which they were asked. So the
    last wish holds, also if the one before it was held up.
*   **macOS asks the person once.** Whoever wants to read what is being read already waits for the
    same answer, and what comes too late, a yes or a no, is there for whoever reads next.

A home that somebody has made up for a trial has no Keychain, and nothing is written there. macOS
would put "Keychain Not Found" in front of whoever sits at this Mac, and the button under it takes
all their passwords away.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future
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

    place = service, account
    with _TURN:
        asked = _OPEN.get(place)
        if asked is None or not asked.reads:
            asked = _ask(place, lambda keychain: keychain.get_password(*place), reads=True)
    return asked.answer(within) or None


def keep(service: str, account: str, secret: str, *, within: float = _WITHIN) -> None:
    """Put it there, in place of the one before. If this raises, it may still get there later:
    as soon as the person has answered whatever macOS asks them."""

    def put(keychain: Any) -> None:
        if not _is_there_one():
            raise FileNotFoundError("this home has no Keychain")
        keychain.set_password(service, account, secret)

    with _TURN:
        asked = _ask((service, account), put)
    asked.answer(within)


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

    with _TURN:
        asked = _ask((service, account), take_away)
    asked.answer(within)


def _is_there_one() -> bool:
    library = Path.home() / "Library"
    return any((library / sign).exists() for sign in _SIGNS_OF_ONE)


# -- one question after the other -------------------------------------------


class _Question:
    """What somebody wants of the Keychain about one secret. It waits for the one ``before``."""

    def __init__(
        self, place: tuple[str, str], ask: Callable[[Any], Any], before: _Question | None, *,
        reads: bool,
    ) -> None:  # fmt: skip
        self.reads = reads
        self._place = place
        self._came: Future[Any] = Future()
        threading.Thread(
            target=self._go, args=(ask, before), name="cortex-keychain", daemon=True
        ).start()

    def _go(self, ask: Callable[[Any], Any], before: _Question | None) -> None:
        if before is not None:
            before._came.exception()
        try:
            # This one and no other: a file of the person's could name a store that is no
            # Keychain. To load it takes a moment, which counts for the time as well.
            from keyring.backends import macOS

            store: Any = macOS
            answer = ask(store.Keyring())
        except Exception as error:
            # What it says may name the account.
            self._came.set_exception(KeychainSilent(type(error).__name__))
        else:
            self._came.set_result(answer)

    def answer(self, within: float) -> Any:
        """Raises :class:`KeychainSilent`. What came is given out once, and nobody keeps it here."""

        try:
            refused = self._came.exception(within)
        except TimeoutError:
            pass
        else:
            with _TURN:
                if _OPEN.get(self._place) is self:
                    del _OPEN[self._place]
            if refused is None:
                return self._came.result()
            raise KeychainSilent(str(refused))
        raise KeychainSilent(f"no answer within {within:g} seconds")


_TURN: Final = threading.Lock()
_OPEN: Final[dict[tuple[str, str], _Question]] = {}
"""The last question about each secret, until somebody has got its answer."""


def _ask(place: tuple[str, str], ask: Callable[[Any], Any], *, reads: bool = False) -> _Question:
    question = _OPEN[place] = _Question(place, ask, _OPEN.get(place), reads=reads)
    return question


__all__ = ["KeychainSilent", "forget", "keep", "read"]
