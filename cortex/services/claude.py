"""Claude, in the way that is chosen at the moment.

Somebody can switch it on and off, choose through whom it is asked, and put a new key into
the keychain. Whoever asks is then built anew, and whatever was only prepared is forgotten.
That takes a moment, because the keychain is asked and a large library is loaded. So it is
done beside everything else, and only those wait for it who want to ask something.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.wire import KeyAnswer
from cortex.libs.ports.spending import Spending
from cortex.services.llm_engine import LLMClient, NoPlanner, create_llm_client
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner

logger = logging.getLogger(__name__)


class Claude:
    """``chosen`` says how Claude is to be asked. It is read each time somebody chooses another
    way."""

    def __init__(
        self,
        chosen: Callable[[], LLMConfig],
        clock: Clock,
        spending: Spending,
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
        *,
        build: Callable[..., LLMClient] = create_llm_client,
    ) -> None:
        self._chosen = chosen
        self._clock = clock
        self._spending = spending
        self._spawn = spawn
        self._build = build
        self._client: LLMClient = NoPlanner()
        self._building: asyncio.Task[object] | None = None

    @property
    def config(self) -> LLMConfig:
        """How it is to be asked, whether or not whoever asks is there already."""

        return self._chosen()

    @property
    def client(self) -> LLMClient:
        """Whoever asks Claude now. Until the one that was chosen last is there, nobody."""

        return self._client

    async def ready(self) -> LLMClient:
        """The same, once it is there."""

        while (building := self._building) is not None:
            await asyncio.wait({building})
        return self._client

    async def state(self) -> str:
        """``ready`` if Claude could be asked now, or in a word why not. Nothing is sent."""

        client = await self.ready()
        if isinstance(client, PrivacyAwarePlanner):
            # Somebody may have signed in meanwhile, or unlocked the Keychain.
            return await client.look_again()
        return client.transport_state

    def choose(self) -> None:
        """It is switched on or off, or to be asked through somebody else."""

        self.forget()
        if isinstance(self._client, PrivacyAwarePlanner):
            self._spawn(self._client.close(), "cortex-claude-ends")
        self._client, self._building = NoPlanner(), None
        # What is chosen while it is being built holds for the next one.
        config = self._chosen()
        if config.privacy.planner_mode == "external_redacted":
            self._building = self._spawn(self._make(config), "cortex-claude")

    async def use_new_key(self) -> KeyAnswer:
        """Take the key that was kept a moment ago, and ask whoever it is for whether it works.
        Nothing of the person's goes along."""

        client = await self.ready()
        if not isinstance(client, PrivacyAwarePlanner):
            return "unknown"
        await asyncio.to_thread(client.reload_credentials)
        return await client.does_the_key_work()

    async def close(self) -> None:
        """Cortex ends. What is on its way is broken off, and what it can have cost is written
        down."""

        if isinstance(self._client, PrivacyAwarePlanner):
            await self._client.close()

    def forget(self) -> None:
        """Nothing that was shown can be sent any more."""

        if isinstance(self._client, PrivacyAwarePlanner):
            self._client.clear_previews()

    async def _make(self, config: LLMConfig) -> None:
        this = asyncio.current_task()
        client: LLMClient = NoPlanner()
        try:
            client = await asyncio.to_thread(
                self._build, config, clock=self._clock, spending=self._spending
            )
        except Exception as error:
            logger.warning("Claude cannot be asked: %s", type(error).__name__)
        finally:
            if self._building is this:
                self._client, self._building = client, None


__all__ = ["Claude"]
