"""The card with a real desk behind it, and programs that do what a test tells them to."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from cortex.libs.schemas.intervention_transaction import (
    InterventionApplyCommand,
    InterventionRestoreCommand,
)
from cortex.libs.schemas.views import SuggestionAct, SuggestionView
from cortex.services.eval.helpfulness import Helpfulness
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.keeping.sessions import Ending
from cortex.services.llm_engine.facts import Facts
from cortex.services.presentation.words import Calendar
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.messenger import Messenger
from cortex.tests.support.clients import FakeClient, FakeClients, browser, desktop, editor
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.transaction_desk import Desk, plan

MINUTE = 60_000
BERLIN = Calendar(ZoneInfo("Europe/Berlin"))


class Stage:
    """The window, a browser and an editor are there, and see what the card says."""

    def __init__(self, **desk: Any) -> None:
        self.desk = Desk(**desk)
        self.clock = self.desk.clock
        self.window, self.browser, self.editor = desktop(), browser(), editor()
        self.clients = FakeClients(self.window, self.browser, self.editor)
        self.shelf = Shelf()
        self.used: dict[str, int] = {}
        self.only_shown = False
        self.watched = False
        self.quiet_asked_for = 0
        self.idle: float | None = 2.0
        """Seconds since somebody touched this Mac."""
        self.breaks: list[str] = []
        """How each break that was taken up is spent, and which were not wanted."""
        self.diary: list[tuple[str, ...]] = []
        self.endings: list[Ending] = []
        self.claude_can_be_asked = False
        self.asked: list[tuple[str, Facts]] = []
        """The suggestions about which somebody wants to see what Claude would get."""
        self.why_not: str | None = None
        """What the last question before something is shown has against it."""
        self.begin()

    def begin(self) -> None:
        """A new process begins, with what was stored."""

        self.helpfulness = Helpfulness(self.shelf, self.clock, lambda name: f"<{name}>")
        self.messenger = Messenger(
            self.desk.coordinator, self.clients, lambda client: self.used.get(client.id, 0),
            lambda name: self.card.heard(name),
        )  # fmt: skip
        self.card = Card(
            clock=self.clock, calendar=lambda: BERLIN, clients=self.clients, desk=self.desk.coordinator,
            hands=self.messenger, consent=self.desk.policy, helpfulness=self.helpfulness,
            diary=self, only_shown=lambda: self.only_shown, not_now=self._not_now,
            rest=self._rest, no_break=self._no_break, breathe=self._breathe,
            has_screen=lambda: self.window in self.clients.there,
            watched=lambda: self.watched, idle=lambda: self.idle, say=self._say,
            may_ask=lambda: self.claude_can_be_asked, ask=self._ask,
        )  # fmt: skip

    # -- as those the card talks to --------------------------------------

    def _say(self, view: SuggestionView) -> None:
        for client in self.clients.there:
            client.say("SUGGESTION_VIEW", view.model_dump(mode="json"))

    async def _not_now(self) -> None:
        self.quiet_asked_for += 1

    async def _rest(self) -> None:
        self.breaks.append("ten minutes away")

    async def _no_break(self) -> None:
        self.breaks.append("none")

    async def _breathe(self) -> object:
        self.breaks.append("on the breathing screen")
        return None

    async def suggested(self, suggestion: str, title: str) -> None:
        self.diary.append(("suggested", title))

    def became(self, suggestion: str, ending: Ending) -> None:
        self.diary.append(("became", str(ending.outcome)))
        self.endings.append(ending)

    async def break_offered(self, *, asked_for: bool) -> None:
        self.diary.append(("break",))

    async def ask(self) -> str | None:
        return self.why_not

    def _ask(self, name: str, facts: Facts) -> None:
        self.asked.append((name, facts))

    @property
    def remembered(self) -> list[tuple[str, str | None]]:
        """What is kept of everything that was said: the reason, and what became of it."""

        kept = json.loads(self.shelf.written["what_was_said"])
        return [(said["reason"], said["became"]) for said in kept["said"]]

    # -- the story -------------------------------------------------------

    async def offers(
        self, *steps: str, hands: Mapping[str, str] | None = None, why_now: tuple[str, ...] = (),
        source: str = "", over_it: bool = False, facts: Facts | None = None, asked: str = "",
    ) -> str | None:  # fmt: skip
        """Cortex has something to say, with these steps. Returns why it was not said. ``source``:
        whose words these are, ``rules`` or ``claude``. ``facts``: what Claude could be asked about it,
        and ``asked`` names the request if it was."""

        written = plan(*(steps or ("docs",)), name=f"int_{uuid4().hex[:8]}")
        if source:
            written.metadata = {"source": source}
            written.causal_explanation = "It has been there for eight minutes. You worked beside it."
        manifest = build_action_manifest(
            written, consent_policy=self.desk.policy, clock=self.clock
        )
        self.desk.name, self.desk.manifest = manifest.intervention_id, manifest
        suggestion = Suggestion(
            "adrift", manifest, written, hands or {}, why_now=why_now, over_it=over_it, facts=facts,
            asked=asked,
        )  # fmt: skip
        return await self.card.offer(suggestion, self.ask)

    @property
    def view(self) -> SuggestionView:
        """What the window shows."""

        return SuggestionView.model_validate(self.window.told("SUGGESTION_VIEW")[-1])

    @property
    def views(self) -> list[SuggestionView]:
        """Everything that the window has shown."""

        return [SuggestionView.model_validate(told) for told in self.window.told("SUGGESTION_VIEW")]

    async def press(
        self, act: str = "do", on: FakeClient | None = None, **changes: Any
    ) -> SuggestionView:
        """Press the button that is on the screen."""

        view = self.view
        said = {
            "id": view.id, "act": act, "manifest_sha256": view.manifest_sha256,
            "step_ids": view.step_ids, "request_id": uuid4().hex, **changes,
        }  # fmt: skip
        await self.card.press(SuggestionAct.model_validate(said), on or self.window)
        return self.view

    def passes(self, milliseconds: int) -> None:
        self.desk.wait(milliseconds)

    # -- as the programs -------------------------------------------------

    def commands(self, client: FakeClient) -> list[InterventionApplyCommand]:
        return [
            InterventionApplyCommand.model_validate(payload)
            for payload in client.told("INTERVENTION_APPLY")
        ]

    def undos(self, client: FakeClient) -> list[InterventionRestoreCommand]:
        return [
            InterventionRestoreCommand.model_validate(payload)
            for payload in client.told("INTERVENTION_RESTORE")
        ]

    async def says(self, client: FakeClient, **said: str) -> SuggestionView:
        """The program reports what came of the last command, step by step."""

        command = [
            payload for name, payload in client.heard
            if name in ("INTERVENTION_APPLY", "INTERVENTION_RESTORE")
        ][-1]  # fmt: skip
        form: Any = InterventionRestoreCommand if "restore_id" in command else InterventionApplyCommand
        about = form.model_validate(command)
        receipts = [self.desk.receipt(about, step, word) for step, word in said.items()]
        batch = self.desk.batch(about, receipts)
        await self.messenger.hear(client, batch.model_dump(mode="json"))
        return self.view
