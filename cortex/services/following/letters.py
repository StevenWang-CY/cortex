"""What the desktop says about focus and strain, and about what Cortex has said.

Each press reaches whoever it concerns, and then everybody who draws something of it is told anew
at once: the day, the days, the page in front and the settings.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from cortex.libs.ports.clients import Client, Clients
from cortex.libs.schemas.realtime import PageWatch
from cortex.libs.schemas.views import FindingAct, SaidAct, SpeakAct
from cortex.libs.schemas.ws_message import Forgotten
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway.letters import Anything, Letter, Table
from cortex.services.eval.helpfulness import BREAK, Helpfulness
from cortex.services.following.findings import Findings
from cortex.services.following.following import Following
from cortex.services.following.pages import Pages
from cortex.services.keeping.today import Today
from cortex.services.suggesting.breaks import Breaks


class AboutFocus:
    """``tell_settings`` tells everybody how the settings are now: quiet hours are among them."""

    def __init__(
        self,
        clients: Clients,
        *,
        following: Following,
        findings: Findings,
        said: Helpfulness,
        breaks: Breaks,
        pages: Pages,
        today: Today,
        tell_settings: Callable[[], Awaitable[None]],
    ) -> None:
        self._clients = clients
        self._following = following
        self._findings = findings
        self._said = said
        self._breaks = breaks
        self._pages = pages
        self._today = today
        self._tell_settings = tell_settings

    def table(self) -> Table:
        """Only the desktop shows any of this, so nobody else says anything about it."""

        return {
            MessageType.SAID_ACT: Letter(SaidAct, self._say, ("desktop",)),
            MessageType.FINDING_ACT: Letter(FindingAct, self._find, ("desktop",)),
            MessageType.SPEAK_ACT: Letter(SpeakAct, self._speak, ("desktop",)),
            MessageType.FORGET_FOCUS: Letter(
                Anything, self._forget, ("desktop",), MessageType.FORGET_FOCUS
            ),
        }

    def gone(self, window: Client) -> None:
        self._pages.gone(window)

    def watch(self, window: Client, watch: PageWatch) -> None:
        self._pages.watch(window, watch.page, on=watch.on)

    async def _say(self, window: Client, act: SaidAct) -> None:
        at = self._following.say(act)
        if at is not None:
            await self._tell(at)

    async def _find(self, window: Client, act: FindingAct) -> None:
        await self._findings.press(act)
        await self._tell_settings()
        self._pages.tell()

    async def _speak(self, window: Client, act: SpeakAct) -> None:
        await self._said.speak_again(act.reason)
        if act.reason == BREAK:
            await self._breaks.begin_anew()
        self._pages.tell()

    async def _forget(self, window: Client, nothing: Anything) -> Forgotten:
        """Everything that is known of focus and strain on this Mac. The days stay."""

        for owner in (self._following, self._findings, self._said, self._breaks):
            await owner.begin_anew()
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
