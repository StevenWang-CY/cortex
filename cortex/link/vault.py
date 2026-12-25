"""This Mac's keys in the Keychain, and whether everything here really is this Mac's.

One item makes this Mac the one that the others know: its identity, and the shared keys as it
received them. It is written once, when this Mac is linked, and before the database hears of
it. It is never written again, because to replace an item the library deletes it first, and
whoever is interrupted there has lost all of it. Keys that came later stand in the signed
roster, sealed for this Mac.

The item also holds a digest of the number that this computer was built with. If that does not
fit, everything here was copied from another Mac, Keychain and all. Two of them under one
name would close each other's connection and write two histories into one log.

The door key of the relay is an item of its own, for it may change. Losing it costs one line
of typing.

What a backup has put back cannot be told from the keys, for they are the same. That is what the
:class:`Mark` is for.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, Protocol

from cortex.libs.utils import hardware, keychain, secrets
from cortex.libs.utils.secrets import KeychainSilent

if TYPE_CHECKING:
    from cortex.link.envelope import Identity, Keyring

logger = logging.getLogger(__name__)

SERVICE: Final = "cortex.link"
_KEYS, _DOOR = "this Mac", "door key"

Nowhere = Literal["gone", "silent", "a copy"]
"""``gone``: there are none, or those of another link. ``silent``: the Keychain does not answer,
so nobody knows; that means not now, and never that there are none."""


class Secrets(Protocol):
    """Where secrets are kept. Every question may raise ``KeychainSilent``."""

    def read(self, name: str) -> str | None: ...

    def says_more_now(self, name: str) -> bool:
        """Whether it is worth reading this again after it was silent, and nobody is bothered by it."""

    def keep(self, name: str, secret: str) -> None: ...

    def forget(self, name: str) -> None: ...


class Keychain:
    """The one of the person. macOS may ask them first, so it can take some seconds."""

    def __init__(self) -> None:
        self._was_locked = False

    def read(self, name: str) -> str | None:
        try:
            return secrets.read(SERVICE, name)
        except KeychainSilent:
            self._was_locked = keychain.state() == "locked"
            raise

    def says_more_now(self, name: str) -> bool:
        """They have answered macOS by now, or it was locked and is open. If they have said no, only
        they can say something else."""

        opened = self._was_locked and keychain.state() == "open"
        return opened or secrets.has_answered(SERVICE, name)

    def keep(self, name: str, secret: str) -> None:
        secrets.keep(SERVICE, name, secret)

    def forget(self, name: str) -> None:
        secrets.forget(SERVICE, name)


@dataclass(frozen=True, slots=True)
class Keys:
    identity: Identity
    keyring: Keyring
    """As it was received. The keys of later epochs are in the roster."""


class Vault:
    """``number`` says which computer this is, and nothing if it cannot tell."""

    def __init__(
        self, store: Secrets, *, number: Callable[[], str] = hardware.number
    ) -> None:
        self._store = store
        self._number = number

    async def keys(self, mac: str) -> Keys | Nowhere:
        """Those of the Mac that has this name in the link."""

        # It brings all of the cryptography along, and most people have one Mac.
        from cortex.link.envelope import Identity, Keyring

        try:
            kept = await asyncio.to_thread(self._store.read, _KEYS)
        except KeychainSilent:
            return "silent"
        if kept is None:
            return "gone"
        try:
            item = json.loads(kept)
            identity, keyring = Identity.from_json(item["identity"]), Keyring.from_json(item["keys"])
            computer = str(item["computer"])
        except (ValueError, LookupError, TypeError, AttributeError):
            return "gone"
        if identity.mac != mac:
            return "gone"
        here = _digest(identity, self._number())
        if here and computer and not hmac.compare_digest(computer, here):
            return "a copy"
        return Keys(identity, keyring)

    async def keep(self, keys: Keys) -> None:
        """In place of those of an earlier link. Raises ``KeychainSilent`` unless they are there
        when this returns: an earlier try, for which macOS has only now asked the person, could
        have come after it."""

        item = {
            "identity": keys.identity.to_json(),
            "keys": keys.keyring.to_json(),
            "computer": _digest(keys.identity, self._number()),
        }
        await asyncio.to_thread(self._store.keep, _KEYS, json.dumps(item))
        if await self.keys(keys.identity.mac) != keys:
            raise KeychainSilent("it does not give back what it was given")

    def says_more_now(self) -> bool:
        """After ``silent``: see :meth:`Secrets.says_more_now`."""

        return self._store.says_more_now(_KEYS) or self._store.says_more_now(_DOOR)

    async def door(self) -> str | None:
        return await asyncio.to_thread(self._store.read, _DOOR)

    async def keep_door(self, key: str) -> None:
        await asyncio.to_thread(self._store.keep, _DOOR, key)

    async def forget(self) -> None:
        """Both of them. Whatever they opened stays shut."""

        await asyncio.to_thread(self._store.forget, _KEYS)
        await asyncio.to_thread(self._store.forget, _DOOR)


class Mark:
    """An empty file that says: what is written down here belongs to this Mac, and is the latest
    there is. No backup contains it. So if there is a link and no mark, all of this was put back
    from one. It is never written again, because the new file would be in the next backup."""

    def __init__(self, path: Path, stays_here: Callable[[Path], None] | None = None) -> None:
        self._path = path
        self._stays_here = stays_here or _leave_out_of_backups

    def is_there(self) -> bool:
        return self._path.exists()

    def set(self) -> None:
        if self._path.exists():
            return
        try:
            self._path.touch(mode=0o600)
            self._stays_here(self._path)
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("A backup would contain the mark of the link: %s", type(error).__name__)

    def remove(self) -> None:
        with contextlib.suppress(OSError):
            self._path.unlink(missing_ok=True)


def _leave_out_of_backups(path: Path) -> None:
    """This file alone, wherever it stands. macOS notes it on the file itself."""

    subprocess.run(
        ["/usr/bin/tmutil", "addexclusion", str(path)], check=True, capture_output=True, timeout=10
    )


def _digest(identity: Identity, number: str) -> str:
    """Tells nobody the number, and fits no other computer. Empty if nobody knows this one's."""

    if not number:
        return ""
    return hmac.new(identity.signing, b"machine" + number.encode(), hashlib.sha256).hexdigest()


__all__ = ["SERVICE", "Keychain", "Keys", "Mark", "Nowhere", "Secrets", "Vault"]
