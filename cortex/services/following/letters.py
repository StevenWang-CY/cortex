"""What the desktop says about focus and strain, and about what Cortex has said.

Each press reaches whoever it concerns. Once it is on the disk, everybody who draws something of it is
told anew: the day, the days and the page in front.
"""

from __future__ import annotations

from cortex.libs.ports.clients import Client, Clients
from cortex.libs.schemas.realtime import PageWatch
from cortex.libs.schemas.views import SaidAct, SpeakAct
from cortex.libs.schemas.ws_message import Forgotten
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway.letters import Anything, Letter, Table
from cortex.services.eval.helpfulness import Helpfulness
from cortex.services.following.following import Following
from cortex.services.following.pages import Pages
from cortex.services.keeping.today import Today
from cortex.services.suggesting.breaks import Breaks
from cortex.services.watching import Learning, Question, Sight


class AboutFocus:
    def __init__(
        self,
        clients: Clients,
        *,
        following: Following,
        sight: Sight,
        question: Question,
        learning: Learning,
        spoken: Helpfulness,
        breaks: Breaks,
        pages: Pages,
        today: Today,
    ) -> None:
        self._clients = clients
        self._following = following
        self._sight = sight
        self._question = question
        self._learning = learning
        self._spoken = spoken
        self._breaks = breaks
        self._pages = pages
        self._today = today

    def table(self) -> Table:
        """Only the desktop shows any of this, so nobody else says anything about it."""

        return {
            MessageType.SAID_ACT: Letter(SaidAct, self._hear, ("desktop",)),
            MessageType.SPEAK_ACT: Letter(SpeakAct, self._speak, ("desktop",)),
            MessageType.FORGET_FOCUS: Letter(
                Anything, self._forget, ("desktop",), MessageType.FORGET_FOCUS
            ),
        }

    def gone(self, window: Client) -> None:
        self._pages.gone(window)

    def watch(self, window: Client, watch: PageWatch) -> None:
        self._pages.watch(window, watch.page, on=watch.on)

    async def _hear(self, window: Client, act: SaidAct) -> None:
        at = self._following.hear(act)
        if at is not None:
            await self._following.estimate.written()
            await self._question.heard(act)
            await self._learning.look()
            await self._tell(at)

    async def _speak(self, window: Client, act: SpeakAct) -> None:
        await self._spoken.speak_again(act.reason)
        self._pages.tell()

    async def _forget(self, window: Client, nothing: Anything) -> Forgotten:
        """Everything that is known of focus and strain on this Mac, and what the camera saw. The days
        stay."""

        for owner in (self._following, self._sight, self._spoken, self._breaks):
            await owner.begin_anew()
        self._learning.forget()
        await self._tell(None)
        return Forgotten(forgotten=True)

    async def _tell(self, at: int | None) -> None:
        """Something else is true of that time now, or of all time."""

        self._today.changed()
        self._pages.tell()
        for window in self._clients.connected("desktop"):
            days = await self._today.days_with(at)
            window.say(MessageType.DAYS_VIEW.value, days.model_dump(mode="json"))


__all__ = ["AboutFocus"]
