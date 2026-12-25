"""A stored transaction that contradicts itself is never believed."""

from __future__ import annotations

import copy
import json
import random
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from countermand.coordinator import State
from pydantic import ValidationError

from cortex.libs.schemas.intervention_transaction import (
    ActionReceipt,
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.libs.schemas.transaction_checks import contradictions
from cortex.tests.unit.transaction_desk import Desk

ROWS = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "transactions_0_6_0.json").read_text(encoding="utf-8")
)["tables"]["intervention_transactions"]
STORED = {row["intervention_id"]: json.loads(row["aggregate_json"]) for row in ROWS}
Damage = Callable[[dict[str, Any]], object]


def test_intact_transactions_have_no_contradiction() -> None:
    for stored in STORED.values():
        assert list(contradictions(InterventionTransaction.model_validate(stored))) == []


DAMAGE: dict[str, tuple[Damage, str]] = {
    "another suggestion's manifest": (lambda t: t.update(intervention_id="int_x"), "belongs to another"),
    "it changed before it began": (lambda t: t.update(created_at_unix_ms=2**50), "before it was created"),
    "no history": (lambda t: t.update(transitions=[]), "no history"),
    "a gap in its history": (lambda t: t["transitions"].pop(2), "has a gap"),
    "its history begins in the middle": (
        lambda t: t["transitions"][0].update(to_state="applied"), "does not begin with a proposal"),
    "an impossible move": (lambda t: t["transitions"][3].update(to_state="kept"), "cannot have gone"),
    "back in time": (lambda t: t["transitions"][2].update(at_unix_ms=1), "back in time"),
    "another state than its history": (lambda t: t.update(state="abandoned"), "not the one its history"),
    "it went on after the end": (lambda t: t.update(updated_at_unix_ms=t["created_at_unix_ms"]), "goes on after"),
    "one permission twice": (
        lambda t: t["authorizations"].append(copy.deepcopy(t["authorizations"][0])), "share one identity"),
    "a permission for something else": (
        lambda t: t["authorizations"][0]["authorization"].update(manifest_sha256="0" * 64),
        "does not belong to this manifest"),
    "used before it was given": (
        lambda t: t["authorizations"][0].update(consumed_at_unix_ms=1), "before it was given"),
    "used at no time": (
        lambda t: t["authorizations"][0].update(consumed_at_unix_ms=None), "does not say when"),
    "unused, but used": (lambda t: t["authorizations"][0].update(state="issued"), "was not used says when"),
    "an undo by the wrong program": (
        lambda t: t["restore_history"][0]["actions"].append(
            {**t["restore_history"][0]["actions"][0], "action_id": "file"}),
        "never asked to make it"),
    "an undo of somebody else's step": (
        lambda t: t["restore_history"][0]["actions"][0].update(owner_client_instance_id="x"),
        "never asked to make it"),
    "an undo that rests on nothing": (
        lambda t: t["restore_history"][0]["actions"][0].update(inverse_receipt_id="rcpt_x"),
        "does not say so"),
    "an undo under way in a finished transaction": (
        lambda t: t.update(active_restore=t["restore_history"][0]), "exactly while"),
    "handed out twice": (
        lambda t: t["dispatch_history"].append(copy.deepcopy(t["dispatch_history"][0])), "in two ways"),
    "handed to somebody it does not concern": (
        lambda t: t["dispatch_history"][0]["action_client_instance_ids"].pop("docs"),
        "does not concern"),
    "a receipt twice": (lambda t: t["receipts"].append(copy.deepcopy(t["receipts"][0])), "share one identity"),
    "a receipt from somebody else": (
        lambda t: t["receipts"][0].update(source_client_id="x"), "was not asked"),
    "a receipt from the wrong program": (
        lambda t: t["receipts"][0].update(source_client_type="vscode"), "was not asked"),
    "a success nobody saw": (
        lambda t: t["receipts"][0].update(after_fingerprint=None), "nobody looked at"),
}


@pytest.mark.parametrize("damage", DAMAGE)
def test_every_contradiction_is_found(damage: str) -> None:
    hurt, sentence = DAMAGE[damage]
    stored = copy.deepcopy(STORED["int_restored"])
    hurt(stored)
    with pytest.raises(ValidationError) as refused:
        InterventionTransaction.model_validate(stored)
    assert "transaction is inconsistent: " in str(refused.value)
    # The first contradiction may be another one; this one is among them.
    found = " | ".join(contradictions(InterventionTransaction.model_construct(**_built(stored))))
    assert sentence in found


def _built(stored: dict[str, Any]) -> dict[str, Any]:
    """The parts of a transaction as objects, without asking whether they fit."""

    fields = InterventionTransaction.model_fields
    intact = InterventionTransaction.model_validate(STORED["int_restored"])
    built = {name: getattr(intact, name) for name in fields}
    for name, value in stored.items():
        if name in ("manifest", "active_restore"):
            kind = type(intact.manifest if name == "manifest" else intact.restore_history[0])
            built[name] = None if value is None else kind.model_validate(value)
        elif name in ("authorizations", "receipts", "transitions", "dispatch_history", "restore_history"):
            kind = type(getattr(intact, name)[0])
            built[name] = [kind.model_validate(one) for one in value]
        else:
            built[name] = value
    return built


MOVES_OF_0_6 = {
    "proposed": "delivered abandoned",
    "delivered": "authorized abandoned",
    "authorized": "applying abandoned",
    "applying": "applied partial failed restoring",
    "applied": "authorized restoring",
    "partial": "authorized restoring",
    "failed": "authorized restoring abandoned",
    "restoring": "applied restored restore_failed",
    "restore_failed": "restoring abandoned",
}
"""Every move Cortex 0.6.0 could make. A suggestion could be agreed to step by step."""


def _odd_moves(*states: str) -> list[str]:
    """What is wrong with a history that goes through these states."""

    stored = copy.deepcopy(STORED["int_restored"])
    first, second = stored["transitions"][:2]
    stored["transitions"] = [first] + [
        {**second, "from_state": came_from, "to_state": target}
        for came_from, target in pairwise(states)
    ]
    found = InterventionTransaction.model_construct(**_built(stored))
    return [sentence for sentence in contradictions(found) if "cannot have gone" in sentence]


def test_every_history_the_last_version_could_write_is_believed() -> None:
    ways = {"proposed": ["proposed"]}
    for _ in MOVES_OF_0_6:
        for state, targets in MOVES_OF_0_6.items():
            for target in targets.split() if state in ways else ():
                ways.setdefault(target, [*ways[state], target])
                assert _odd_moves(*ways[state], target) == []
    assert set(ways) == {*MOVES_OF_0_6, "restored", "abandoned"}
    assert _odd_moves("proposed", "delivered", "applying", "kept") == [
        "it cannot have gone from applying to kept"
    ]
    assert _odd_moves("proposed", "authorized") != []


@pytest.mark.parametrize(
    ("older", "goes_on", "ends"),
    [("authorized", "applying abandoned", "restoring failed"), ("partial", "authorized restoring", "failed")],
)
def test_a_row_in_a_state_there_is_no_more_is_one_that_is_just_being_made(
    older: str, goes_on: str, ends: str
) -> None:
    """No released version ever left one there. If one is found all the same, it comes to an
    end like an approval that nobody sees through any more."""

    stored = InterventionTransaction.model_validate(STORED["int_restored"])
    assert stored.model_copy(update={"state": older}).stage is State.APPLYING
    before = ("proposed", "delivered", *(() if older == "authorized" else ("applying",)), older)
    everywhere = [*State, "authorized", "partial"]
    found = {target for target in everywhere if not _odd_moves(*before, target)}
    assert found == {*goes_on.split(), *ends.split()}


def test_random_damage_is_refused_or_harmless() -> None:
    """Whatever is still accepted says the same about what is there."""

    chance = random.Random(3)
    accepted = 0
    for _ in range(400):
        stored = copy.deepcopy(chance.choice(list(STORED.values())))
        part = stored[chance.choice(["receipts", "authorizations", "dispatch_history", "transitions"])]
        victim = chance.choice(part)
        key = chance.choice(list(victim))
        victim[key] = chance.choice([None, 1, "x", victim[key], {}])
        try:
            found = InterventionTransaction.model_validate(stored)
        except ValidationError:
            continue
        accepted += 1
        intact = InterventionTransaction.model_validate(STORED[found.intervention_id])
        assert found.evidence == intact.evidence
        assert found.state == intact.state
    assert 0 < accepted < 200


def test_a_journal_files_every_transaction_under_its_own_name() -> None:
    with pytest.raises(ValidationError, match="key mismatch"):
        InterventionTransactionJournal.model_validate({"transactions": {"x": STORED["int_applied"]}})


# -- how an undo ended ------------------------------------------------------------------


async def test_only_an_undo_that_worked_can_say_how_it_ended() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    await desk.say(command, docs="made")
    undo = await desk.undo()
    assert undo is not None
    for number, how in enumerate(("undone", "gone", "left", "nothing"), start=2):
        said = desk.receipt(undo, "docs", how, attempt=number)
        assert (said.disposition, said.proof) == (how, "gone")
    for command_, said in ((command, "made"), (undo, "stuck")):
        with pytest.raises(ValidationError, match="how it ended"):
            desk.receipt(command_, "docs", said, disposition="undone")
    with pytest.raises(ValidationError):
        desk.receipt(undo, "docs", "undone", disposition="lost")


def test_receipts_from_before_there_was_a_word_for_it_still_count() -> None:
    old = [receipt for receipt in STORED["int_restored"]["receipts"] if "disposition" not in receipt]
    assert len(old) == 4
    assert {ActionReceipt.model_validate(receipt).disposition for receipt in old} == {None}
