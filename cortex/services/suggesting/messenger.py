"""Takes a command to the programs that carry it out, and brings back what they report.

The desk decides and writes down. Here it is only said, to whom it has to be said, and in
this order: a command is on its way before anybody can want it back, because it is said
in the same moment in which it is written down who is handed it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any, Protocol

from pydantic import ValidationError

from cortex.libs.ports.clients import BROWSERS, EDITORS, Client, Clients
from cortex.libs.schemas.intervention_transaction import (
    InterventionApplyCommand,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
    ManifestAction,
)
from cortex.services.intervention_engine.transaction import ReceiptAnswer, ToSay
from cortex.services.presentation.story import Program
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

PATIENCE = 1.5
"""Seconds. Somebody has just pressed a button."""
_KINDS = {"browser": BROWSERS, "editor": EDITORS}


class Desk(Protocol):
    async def bind_dispatch_targets(
        self, command_id: str, action_client_instance_ids: Mapping[str, str]
    ) -> None: ...
    async def give_up(self, authorization_id: str) -> InterventionRestoreCommand | None: ...
    async def receive(
        self, batch: InterventionReceiptBatch, *, client_type: str, client_id: str
    ) -> ReceiptAnswer: ...
    async def what_to_say(self, client_id: str, *, just_connected: bool = False) -> ToSay: ...


class Messenger:
    """``used`` says when somebody was in an editor window last. ``heard`` is called with the
    name of a suggestion after a report about it."""

    def __init__(
        self,
        desk: Desk,
        clients: Clients,
        used: Callable[[Client], int],
        heard: Callable[[str], Awaitable[None]],
    ) -> None:
        self._desk = desk
        self._clients = clients
        self._used = used
        self._heard = heard

    # -- who does what -----------------------------------------------------

    def places(self, hands: Mapping[str, str]) -> list[Program]:
        """The programs that are there, first those that would be asked first."""

        there = self._clients.connected(*BROWSERS, *EDITORS)
        ranked = sorted(there, key=lambda c: (c.id not in hands.values(), -self._used(c)))
        return [Program(client.id, client.kind, client.since) for client in ranked]

    async def _find(
        self, steps: Iterable[ManifestAction], hands: Mapping[str, str], pressed_on: Client
    ) -> dict[str, Client]:
        """Who carries out the steps of each kind. All of one kind go to one program.

        Whoever named a tab or a file has it. A page opens where the button was pressed, if
        that was in a browser. Else it is the program that was used last.
        """

        found: dict[str, Client] = {}
        for executor in {step.executor for step in steps}:
            mine = [step for step in steps if step.executor == executor]
            there = self._clients.connected(*_KINDS.get(executor, ()))
            if not there:
                continue
            named = next((client for client in there if client.id == hands.get(executor)), None)
            if any(step.capability == "open_workspace_file" for step in mine):
                named = await self._who_has(mine, there) or named
            elif executor == "browser" and all(s.capability != "highlight_tab" for s in mine):
                named = next((client for client in there if client.id == pressed_on.id), named)
            found[executor] = named or max(there, key=self._used)
        return found

    async def _who_has(
        self, steps: Iterable[ManifestAction], there: Iterable[Client]
    ) -> Client | None:
        """The window that has this repository open, the one used last if there are several."""

        wanted = {
            _repository(step.parameters["suggested_action"]["metadata"].get("repository"))
            for step in steps
        }
        windows = sorted(there, key=self._used, reverse=True)
        reports = await asyncio.gather(
            *(client.ask("WORKSPACE_REPORT", within=PATIENCE) for client in windows)
        )
        for client, report in zip(windows, reports, strict=True):
            if wanted <= _repositories(report):
                return client
        return None

    # -- commands ----------------------------------------------------------

    async def hand_out(
        self, command: InterventionApplyCommand, hands: Mapping[str, str], pressed_on: Client
    ) -> None:
        """Take the command to whoever is needed for it. If one is missing, nothing is done."""

        found = await self._find(command.actions, hands, pressed_on)
        name = command.authorization.authorization_id
        try:
            targets = {step.action_id: found[step.executor].id for step in command.actions}
            await self._desk.bind_dispatch_targets(name, targets)
        except KeyError:
            logger.info("Nobody is there to do this")
            await self._desk.give_up(name)
        except ValueError as error:
            logger.warning("A command was not sent: %s", error)
            await self._desk.give_up(name)
        else:
            # Nothing may be waited for from here on, or an undo could overtake this.
            for client in found.values():
                client.say("INTERVENTION_APPLY", command.model_dump(mode="json"))

    async def tell(self, client: Client, *, just_connected: bool = False) -> bool:
        """Say to this client what the desk has for it: undos, and what is kept for good.
        Returns whether that was anything."""

        due = await self._desk.what_to_say(client.id, just_connected=just_connected)
        for undo in due.undos:
            client.say("INTERVENTION_RESTORE", undo.model_dump(mode="json"))
        for known in due.kept:
            client.say(
                "INTERVENTION_TRANSACTION_STATE",
                _kept(known.intervention_id, known.manifest.manifest_sha256),
            )
        return bool(due.undos or due.kept)

    async def tell_all(self) -> bool:
        """The same for everybody who is there. Ask again and again: an undo is said until it
        is answered, less and less often."""

        there = self._clients.connected(*BROWSERS, *EDITORS)
        return any([await self.tell(client) for client in there])

    # -- reports -----------------------------------------------------------

    async def hear(self, client: Client, said: Mapping[str, Any]) -> None:
        """A client reports what it did. It is always told what became of the report."""

        try:
            batch = InterventionReceiptBatch.model_validate(said)
        except ValidationError as error:
            # Not what is in it: that names a page or a file.
            mistakes = error.error_count()
            logger.warning("%s sent a report nobody can read (%d mistakes)", client.kind, mistakes)
            self._reject(client, _names(said), "nobody here can read this report", final=True)
            return
        names = [receipt.receipt_id for receipt in batch.receipts]
        try:
            answer = await self._desk.receive(batch, client_type=client.kind, client_id=client.id)
        except StorageError as error:
            logger.error("A report could not be written down: %s", error)
            self._reject(client, names, "it could not be written down now", final=False)
            return
        if answer.verdict == "unknown":
            self._reject(client, names, answer.why, final=True)
            if answer.state is None:
                # It was erased here. Nobody will ever want it back, so it can go there too.
                client.say(
                    "INTERVENTION_TRANSACTION_STATE",
                    _kept(batch.intervention_id, batch.manifest_sha256),
                )
            return
        assert answer.state is not None, "whatever was taken in belongs to a suggestion"
        client.say(
            "INTERVENTION_TRANSACTION_STATE",
            {
                "intervention_id": batch.intervention_id,
                "authorization_id": batch.authorization_id,
                "manifest_sha256": batch.manifest_sha256,
                "state": answer.state.value,
                "receipt_results": [
                    {
                        "receipt_id": receipt.receipt_id,
                        "action_id": receipt.action_id,
                        "status": getattr(receipt.status, "value", receipt.status),
                        "detail": receipt.verification_detail or "",
                    }
                    for receipt in batch.receipts
                ],
            },
        )
        if answer.undo is not None:
            await self.tell_all()
        await self._heard(batch.intervention_id)

    @staticmethod
    def _reject(client: Client, names: list[str], why: str, *, final: bool) -> None:
        client.say(
            "INTERVENTION_RECEIPT_REJECTED",
            {"receipt_ids": names, "reason": why, "final": final},
        )


def _kept(suggestion: str, digest: str) -> dict[str, Any]:
    """It stays for good. Whoever made it can forget how to take it back."""

    return {
        "intervention_id": suggestion, "manifest_sha256": digest, "state": "kept",
        "receipt_results": [],
    }  # fmt: skip


def _names(said: Mapping[str, Any]) -> list[str]:
    """The names of receipts, as far as they can be found in something malformed."""

    receipts = said.get("receipts")
    entries = [entry for entry in receipts if isinstance(entry, dict)] if isinstance(receipts, list) else []
    return [str(entry["receipt_id"])[:128] for entry in entries if entry.get("receipt_id")][:32]


def _repositories(report: Mapping[str, Any]) -> set[str]:
    file, more = report.get("file"), report.get("repositories")
    names = [file.get("repository")] if isinstance(file, dict) else []
    return {_repository(name) for name in [*names, *(more if isinstance(more, list) else [])]}


def _repository(name: object) -> str:
    return str(name or "").casefold()


__all__ = ["Messenger"]
