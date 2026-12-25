"""Names of things that tell nothing to anybody.

A repository or a site is only ever compared with itself. So it is kept as a digest that nobody can
guess back without a key, and the key lies beside the rows. Once that is made anew, the old digests
stand for nothing any more.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Any

from cortex.libs.ports.store import Store
from cortex.services.keeping.record import Record
from cortex.storage.key_value_store import DIGESTS

_LETTERS = 16


class Names:
    def __init__(self, store: Store) -> None:
        self._record = Record(store, DIGESTS, self._to_json)
        self._key = secrets.token_bytes(32)

    async def load(self) -> None:
        kept = await self._record.read()
        if kept:
            self._key = bytes.fromhex(kept["key"])
        else:
            await self._record.write()

    def digest(self, name: str) -> str:
        return hmac.new(self._key, name.encode(), sha256).hexdigest()[:_LETTERS]

    async def anew(self) -> None:
        """From now on everything has another name."""

        self._key = secrets.token_bytes(32)
        await self._record.write()

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """The key goes with everything else, and another one comes."""

        yield
        await self.anew()

    def _to_json(self) -> dict[str, Any]:
        return {"key": self._key.hex()}


__all__ = ["Names"]
