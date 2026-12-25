"""A coordinator, and a browser and an editor that report what a test tells them to.

What came of a step is for the test to say. How it is reported is not: the programs
number, repeat and forget as ``countermand.participant`` does.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from countermand.participant import FIRST_NUMBER, LAST_NUMBER

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction, UIPlan
from cortex.libs.schemas.intervention_transaction import (
    ActionReceipt,
    AuthorizationDenied,
    InterventionApplyCommand,
    InterventionAuthorizationRequest,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.transaction import (
    InterventionTransactionCoordinator,
    ReceiptAnswer,
    ToSay,
    build_action_manifest,
)
from cortex.services.intervention_engine.transaction_store import (
    InMemoryInterventionTransactionStore,
)

BROWSER = ("chrome", "browser_1")
EDITOR = ("vscode", "editor_1")
MINUTE_MS = 60_000

STEPS = {
    "docs": SuggestedAction(
        action_id="docs", action_type="open_url", target="https://docs.example.org/split",
        label="Open the reference", reason="It explains the error",
    ),
    "search": SuggestedAction(
        action_id="search", action_type="search_error", target="TypeError in split",
        label="Search for the error",
    ),
    "file": SuggestedAction(
        action_id="file", action_type="resume_last_active_file", target="/work/parser.py:88",
        label="Show parser.py",
    ),
}
"""Two for the browser, one for the editor."""

SAID: dict[str, dict[str, Any]] = {
    "made": {"status": "succeeded", "note": {}},
    "already": {"status": "already_complete", "note": {"noEffect": True}},
    "failed": {"status": "failed"},
    "unsure": {"status": "failed", "note": {"cortexEffectMayExist": True}},
    "undone": {"status": "succeeded", "note": {}, "disposition": "undone"},
    "gone": {"status": "already_complete", "note": {"noEffect": True}, "disposition": "gone"},
    "left": {"status": "already_complete", "note": {"noEffect": True}, "disposition": "left"},
    "nothing": {
        "status": "already_complete", "note": {"noEffect": True}, "disposition": "nothing",
    },
    "stuck": {"status": "failed", "note": {}},
}
"""What a participant may say, in the words of ``countermand.participant``."""


@dataclass
class Memory:
    """What the programs remember of their steps, as far as the desk can tell."""

    said: dict[tuple[str, str], tuple[str, str, ActionReceipt]] = field(default_factory=dict)
    """The latest report about each step: to which command, and in which word."""
    let_go: set[str] = field(default_factory=set)
    """Suggestions that are kept. How to take them back is forgotten."""

    def again(self, about: tuple[str, str], command: str, word: str) -> ActionReceipt | None:
        """The report that was made before, if a real program has nothing new to say.

        A command that comes again is answered with the latest report, letter for letter.
        Only what could not be taken back is tried once more, and that is news only if
        something else comes of it.
        """

        to, before, receipt = self.said.get(about, ("", "", None))
        return receipt if to == command and (before != "stuck" or word == "stuck") else None

    def next_number(self, about: tuple[str, str], phase: str, word: str) -> int:
        """Every report about a step has the next number, whichever command it answers.

        The first belongs to the command to do, and the last to whoever has never heard of
        the step and has nothing to take back.
        """

        if about in self.said:
            return min(self.said[about][2].attempt + 1, LAST_NUMBER)
        if phase == "apply":
            return FIRST_NUMBER
        return LAST_NUMBER if word == "nothing" else FIRST_NUMBER + 1


class RecordingStore(InMemoryInterventionTransactionStore):
    """Writes down what it is asked to write, and fails when it is told to.

    Like a real one it lets others go on before and after everything it does.
    """

    def __init__(self) -> None:
        super().__init__()
        self.commits: list[tuple[list[str], list[str], bool]] = []
        """Changed, forgotten, firm."""
        self.loads = 0
        self.fail: str | None = None
        """``before`` or ``after`` the next write."""

    async def load(self) -> InterventionTransactionJournal:
        self.loads += 1
        await asyncio.sleep(0)
        journal = await super().load()
        await asyncio.sleep(0)
        return journal

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        fail, self.fail = self.fail, None
        await asyncio.sleep(0)
        if fail == "before":
            raise OSError("the disk is full")
        await super().commit(changed, forgotten, firm=firm)
        self.commits.append(([item.intervention_id for item in changed], list(forgotten), firm))
        await asyncio.sleep(0)
        if fail == "after":
            raise OSError("the disk went away")


class Shelf:
    """Where consent is kept. It can fail."""

    def __init__(self, kept: dict[str, Any] | None = None) -> None:
        self.kept = kept
        self.writes = 0
        self.broken = False

    async def get_json(self, key: str) -> dict[str, Any] | None:
        self._check()
        return copy.deepcopy(self.kept)

    async def set_json(self, key: str, value: dict[str, Any]) -> None:
        self._check()
        self.kept = copy.deepcopy(value)
        self.writes += 1

    def _check(self) -> None:
        if self.broken:
            raise OSError("the disk is gone")


class Desk:
    """Everything a story about one suggestion needs."""

    def __init__(self, *steps: str | SuggestedAction, name: str = "int_1", **options: Any) -> None:
        self.clock = FakeClock(
            wall_unix_ms=1_900_000_000_000, mono_ns=15_000_000_000, _boot_id=UUID(int=6)
        )
        self.shelf = Shelf()
        self.ladder = self.next_ladder()
        self.store = RecordingStore()
        self.options = options
        self.coordinator = self._coordinator()
        self.name = name
        self.manifest = self.propose(name, *(steps or ("docs",)))
        self.memory = Memory()
        self._presses = 0

    def next_ladder(self) -> ConsentLadder:
        """What the next process knows of consent."""

        self.policy = ConsentPolicy()
        return ConsentLadder(self.policy, self.shelf, self.clock)

    def _coordinator(self) -> InterventionTransactionCoordinator:
        return InterventionTransactionCoordinator(
            self.ladder, store=self.store, clock=self.clock, **self.options
        )

    def propose(self, name: str, *steps: str | SuggestedAction) -> Any:
        return build_action_manifest(
            plan(*steps, name=name), consent_policy=self.policy, clock=self.clock
        )

    @classmethod
    async def open(cls, *steps: str | SuggestedAction, **options: Any) -> Desk:
        """With the suggestion on the screen."""

        desk = cls(*steps, **options)
        await desk.show(desk.manifest)
        return desk

    async def show(self, manifest: Any) -> None:
        await self.coordinator.register_proposal(manifest)
        await self.coordinator.mark_delivered(manifest.intervention_id)

    async def restart(self) -> list[InterventionRestoreCommand]:
        """The process ends, however it does, and a new one begins."""

        self.clock.reboot(monotonic_ns=1_000_000_000)
        self.coordinator = self._coordinator()
        await self.coordinator.begin_again()
        return await self.undos()

    async def undos(self) -> list[InterventionRestoreCommand]:
        """Everything that is being taken back, as it stands on the disk."""

        stored = (await self.store.load()).transactions.values()
        return [t.active_restore for t in stored if t.active_restore and t.state == "restoring"]

    def wait(self, milliseconds: int) -> None:
        self.clock.advance(wall_ms=milliseconds, monotonic_ns=milliseconds * 1_000_000)

    # -- what a person does ------------------------------------------------

    def request(self, *steps: str, **changes: Any) -> InterventionAuthorizationRequest:
        self._presses += 1
        return InterventionAuthorizationRequest(
            **{
                "authorization_request_id": f"press_{self._presses}",
                "intervention_id": self.name,
                "manifest_sha256": self.manifest.manifest_sha256,
                "approved_action_ids": tuple(sorted(steps)),
                "source_surface": "desktop",
                "requested_at_unix_ms": self.clock.unix_ms(),
                "requested_at_mono_ns": self.clock.monotonic_ns(),
                "boot_id": self.clock.boot_id,
                **changes,
            }
        )

    async def press(self, *steps: str, **changes: Any) -> Any:
        return await self.coordinator.authorize_and_consume(
            self.request(*steps, **changes), source_client_id="shell"
        )

    async def refused(self, *steps: str, **changes: Any) -> str:
        """Press, and expect nothing to come of it. Returns why."""

        answer = await self.press(*steps, **changes)
        assert isinstance(answer, AuthorizationDenied), answer
        return answer.reason_code

    async def agree(self, *steps: str) -> InterventionApplyCommand:
        """Press, and hand the steps to the browser and the editor."""

        command = await self.press(*(steps or (step.action_id for step in self.steps)))
        assert isinstance(command, InterventionApplyCommand), command
        await self.hand_out(command)
        return command

    async def undo(self) -> InterventionRestoreCommand | None:
        """Press Undo, and hand it out."""

        command = await self.coordinator.undo(self.name)
        if command is not None:
            await self.hand_out(command)
        return command

    @property
    def steps(self) -> Any:
        return self.manifest.body.actions

    # -- what the programs do ----------------------------------------------

    async def hand_out(self, command: InterventionApplyCommand | InterventionRestoreCommand) -> None:
        name, _ = named(command)
        await self.coordinator.bind_dispatch_targets(name, self.owners(command))

    def owners(self, command: InterventionApplyCommand | InterventionRestoreCommand) -> dict[str, str]:
        if isinstance(command, InterventionRestoreCommand):
            return {back.action_id: back.owner_client_instance_id for back in command.actions}
        return {
            step.action_id: (BROWSER if step.executor == "browser" else EDITOR)[1]
            for step in command.actions
        }

    def receipt(
        self,
        command: InterventionApplyCommand | InterventionRestoreCommand,
        step: str,
        said: str,
        **changes: Any,
    ) -> ActionReceipt:
        """One report. ``said`` may add a reason: "failed: The browser did not open the page".

        With ``changes`` it is one that no real program would write.
        """

        name, phase = named(command)
        said, _, why = said.partition(": ")
        about = (self.name, step)
        assert phase == "apply" or said == "left" or self.name not in self.memory.let_go, (
            "a change that is kept cannot be taken back"
        )
        if not changes and (before := self.memory.again(about, name, said)) is not None:
            return before
        number = changes.pop("attempt", None) or self.memory.next_number(about, phase, said)
        word = {**SAID[said]}
        note, status = word.pop("note", None), word["status"]
        worked = status != "failed"
        receipt = ActionReceipt(
            **{
                "receipt_id": f"rcpt_{name[-6:]}_{step}_{number}",
                "intervention_id": self.name,
                "authorization_id": name,
                "manifest_sha256": self.manifest.manifest_sha256,
                "action_id": step,
                "phase": phase,
                "attempt": number,
                "idempotency_key": f"{name}:{step}:{phase}:{number}",
                "started_at_unix_ms": self.clock.unix_ms(),
                "ended_at_unix_ms": self.clock.unix_ms(),
                "started_at_mono_ns": self.clock.monotonic_ns(),
                "ended_at_mono_ns": self.clock.monotonic_ns(),
                "duration_ms": 0,
                "boot_id": UUID(int=1),
                "inverse_payload_json": None
                if note is None
                else json.dumps(note, separators=(",", ":")),
                "verification": "verified" if worked else "failed",
                "verification_detail": why or f"{step} is {said}",
                "after_fingerprint": hashlib.sha256(said.encode()).hexdigest() if worked else None,
                "error_code": None if worked else said,
                **word,
                **changes,
            }
        )
        if not changes:
            self.memory.said[about] = name, said, receipt
        return receipt

    def batch(
        self,
        command: InterventionApplyCommand | InterventionRestoreCommand,
        receipts: Iterable[ActionReceipt],
        **changes: Any,
    ) -> InterventionReceiptBatch:
        return InterventionReceiptBatch(
            **{
                "intervention_id": self.name,
                "manifest_sha256": self.manifest.manifest_sha256,
                "authorization_id": named(command)[0],
                "receipts": tuple(receipts),
                **changes,
            }
        )

    async def tell(
        self, batch: InterventionReceiptBatch, by: tuple[str, str] = BROWSER
    ) -> ReceiptAnswer:
        return await self.coordinator.receive(batch, client_type=by[0], client_id=by[1])

    async def say(
        self, command: InterventionApplyCommand | InterventionRestoreCommand, **said: str
    ) -> ReceiptAnswer:
        """``docs="made"``: each program reports its steps. Returns the last answer."""

        editors = {step.action_id for step in self.steps if step.executor == "editor"}
        answer = None
        for by, mine in (
            (BROWSER, {k: v for k, v in said.items() if k not in editors}),
            (EDITOR, {k: v for k, v in said.items() if k in editors}),
        ):
            if mine:
                receipts = [self.receipt(command, step, word) for step, word in mine.items()]
                answer = await self.tell(self.batch(command, receipts), by)
        assert answer is not None
        return answer

    async def ask(self, by: tuple[str, str], *, just_connected: bool = False) -> ToSay:
        """The timer of the desk: tell this program what it has to be told now."""

        news = await self.coordinator.what_to_say(by[1], just_connected=just_connected)
        self.memory.let_go |= {kept.intervention_id for kept in news.kept}
        return news

    # -- what is left of it ------------------------------------------------

    async def transaction(self) -> InterventionTransaction:
        found = await self.coordinator.get_transaction(self.name)
        assert found is not None
        return found

    async def state(self) -> str:
        return str((await self.transaction()).state)


def plan(*steps: str | SuggestedAction, name: str = "int_1", **changes: Any) -> InterventionPlan:
    return InterventionPlan(
        **{
            "intervention_id": name,
            "level": "overlay_only",
            "situation_summary": "The same error came up four times.",
            "headline": "Look at how split works",
            "primary_focus": "parser.py",
            "micro_steps": ["Read the error once more"],
            "ui_plan": UIPlan(),
            "suggested_actions": [
                STEPS[step].model_copy(deep=True) if isinstance(step, str) else step
                for step in steps
            ],
            **changes,
        }
    )


def named(command: InterventionApplyCommand | InterventionRestoreCommand) -> tuple[str, str]:
    """The name of a command, and the phase its answers carry."""

    if isinstance(command, InterventionRestoreCommand):
        return command.restore_id, command.phase.value
    return command.authorization.authorization_id, "apply"
