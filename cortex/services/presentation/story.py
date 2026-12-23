"""Reads a suggestion out of the journal, so that it can be told.

What a card says rests on what was written down and reported, never on what
somebody meant to do or what a surface remembers. Where the journal cannot tell,
neither can the card.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from countermand.coordinator import Proof, State, Why, balance

from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.intervention_transaction import (
    EXECUTOR_OF_CLIENT,
    ActionReceipt,
    InterventionLifecycleState,
    InterventionTransaction,
    ManifestAction,
)
from cortex.services.intervention_engine import records
from cortex.services.intervention_engine.manifest import searched_for
from cortex.services.presentation import suggestion
from cortex.services.presentation.suggestion import THINGS, Kind, Step, Story
from cortex.services.presentation.words import count, listed, sentence

LONGEST = 160
"""Characters of a name or a reason that fit on a card."""
_A_MOMENT_MS = 60_000
"""So long nobody is told that a program does not answer."""

KINDS: Mapping[str, Kind] = MappingProxyType(
    {
        "open_url": "open",
        "search_error": "search",
        "highlight_tab": "bring",
        "resume_last_active_file": "show",
        "open_workspace_file": "show",
    }
)
"""What each capability looks like to a person."""
_NAMES = {"chrome": "Chrome", "edge": "Edge", "vscode": "VS Code"}
_STAYS: Mapping[Kind, str] = {
    "open": "open", "search": "open", "bring": "in front", "show": "open",
}
_IN_OUR_WORDS = {
    "interrupted": "{} was interrupted",
    "cannot_prepare": "{} was interrupted",
    "cannot_tell": "{} was interrupted",
    "memory_lost": "{} no longer knows what it has changed",
}
"""Codes under which a participant passes on the text of an error, or speaks of
itself as "here". Under every other code it sends a sentence for the person."""
_NOBODY_ASKED: Mapping[str, str] = MappingProxyType(
    {
        Why.WITHDRAWN: "You changed what Cortex may do after this was agreed to",
        Why.STOPPING: "Cortex was closed before it was done",
    }
)
"""Why something is taken back that no step and no program is to blame for."""
_CUT_SHORT = {Why.ASKED: "You took it back before it was done", **_NOBODY_ASKED}
"""Why an approval ended that nobody has seen through, if it was not for its time."""
_VERB = re.compile(
    r"^(?:(?:go|jump|switch|return)(?: back)? to|look (?:at|up)|(?:pull|bring) up|check out"
    r"|(?:re-?)?(?:open|read|visit|view)|see|show|check|browse|review|consult|watch|find)\b\s*",
    re.IGNORECASE,
)
"""How a model begins the label of a button. The card has a verb of its own."""


@dataclass(frozen=True, slots=True)
class Program:
    """A browser or an editor that is connected now."""

    id: str
    """Names this browser profile or editor window, also after a restart."""
    client: str
    """What it calls itself: ``chrome``, ``edge``, ``vscode``."""
    since: int = 0
    """When it connected, in Unix milliseconds."""

    @property
    def kind(self) -> str:
        """The steps it carries out."""

        return EXECUTOR_OF_CLIENT.get(self.client, "")


def read_story(
    plan: InterventionPlan | None,
    transaction: InterventionTransaction,
    places: Sequence[Program],
    now: int,
) -> Story:
    """Say everything that is known about one suggestion at this moment.

    ``plan`` has the words of the model, and is ``None`` when nobody kept them.
    ``places`` are the programs that are connected, first the one that would be
    asked first.
    """

    stage = transaction.stage
    offered = stage in (State.PROPOSED, State.DELIVERED)
    steps = [step for step in _agreed_to(transaction) if step.capability in KINDS]
    ends, because = transaction.open_until_unix_ms, _because(transaction, places)
    undo = transaction.restore_history[-1] if transaction.restore_history else None
    return Story(
        id=transaction.intervention_id,
        headline=plan.headline if plan else next((_suggested(step)["label"] for step in steps), ""),
        summary=plan.situation_summary if plan else "",
        steps=tuple(_step(step, transaction, places, because) for step in steps),
        tips=tuple(tip.text for tip in plan.micro_steps) if plan and not steps else (),
        reasons=_facts(plan.causal_explanation) if plan else (),
        manifest_sha256=transaction.manifest.manifest_sha256,
        agreed=not offered,
        taking_back=stage is State.RESTORING,
        gave_up=undo is not None and undo.reason == "partial_compensation",
        because=because,
        stuck=stage is State.RESTORE_FAILED,
        closed=stage in (State.KEPT, State.ABANDONED)
        or (offered and ends is not None and ends <= now)
        or not (steps or plan),
        ends=ends,
        changed_at=transaction.transitions[-1].at_unix_ms,
        obstacle=_nobody_for(steps, places) if offered else _waiting(transaction, places, now),
    )


def _because(transaction: InterventionTransaction, places: Sequence[Program]) -> str:
    """Why Cortex began to take it back by itself, if it did. Whether a step has failed is for
    the step to say, and it cannot say so any more once it is undone."""

    moves, taken_back = reversed(transaction.transitions), InterventionLifecycleState.RESTORING
    why = next((move.reason for move in moves if move.to_state == taken_back), "")
    if why != Why.OVER:
        return _NOBODY_ASKED.get(why, "")
    # Whatever they have said since, the undo that was given then rests on no report.
    first = transaction.restore_history[0]
    silent = {back.action_id for back in first.actions if back.inverse_receipt_id is None}
    who = listed(_called(silent, transaction, places))
    return f"{who} did not answer in time" if who else ""


def _agreed_to(transaction: InterventionTransaction) -> list[ManifestAction]:
    """All steps. In versions up to 0.6 somebody may have agreed to some of them only."""

    permitted = {
        step
        for entry in transaction.authorizations
        for step in entry.authorization.authorized_action_ids
    }
    steps = transaction.manifest.body.actions
    return [step for step in steps if step.action_id in permitted or not permitted]


# -- where a step stands ----------------------------------------------------


def _step(
    step: ManifestAction,
    transaction: InterventionTransaction,
    places: Sequence[Program],
    because: str,
) -> Step:
    kind = KINDS[step.capability]
    state, said = _stands(step.action_id, transaction)
    who = _doer(step, transaction, places)
    trouble = ""
    if said is not None:
        trouble = _reason(said, who.called)
    elif transaction.stage is State.RESTORE_FAILED and step.action_id in _waits_for(transaction):
        # It was waited for in vain. What became of the change since, nobody knows.
        silent = "has not answered" if who.there else "has not been back"
        trouble = f"{who.called} {silent} since, so the {THINGS[kind]} may still be there"
    elif state in ("failed", "unsure"):
        # Nobody has ever heard what came of it, for the same reason for which all of it ended.
        late = f"{who.called} did not answer in time" if who.asked else _nobody_for([step], places)
        trouble = because or _cut_short(transaction) or late
    place = _site(step) if kind in ("open", "bring") else ""
    return Step(
        id=step.action_id, kind=kind, name=_name(step), state=state, trouble=trouble,
        place=place or who.name or step.executor.capitalize(),
    )


def _stands(
    step: str, transaction: InterventionTransaction
) -> tuple[suggestion.State, ActionReceipt | None]:
    """Where a step stands, and the report that says why, if there is a reason to tell."""

    said = sorted(
        (receipt for receipt in transaction.receipts if receipt.action_id == step),
        key=lambda receipt: receipt.attempt,
    )
    latest = {receipt.proof: receipt for receipt in said}
    ways = {receipt.disposition: receipt for receipt in said}
    there, gone = balance(transaction.evidence), Proof.GONE in latest
    stuck = latest.get(Proof.STUCK)
    if "left" in ways:
        return "yours", ways["left"]
    if step in there.made:
        # What stood in the way of an earlier undo may not do so any more.
        return "done", stuck if stuck and stuck.authorization_id == _last_undo(transaction) else None
    if step in there.unsure:
        return "unsure", latest[Proof.UNSURE]
    if gone and (Proof.MADE in latest or ways.keys() & {"undone", "gone"}):
        return "undone", None
    word = next((receipt for receipt in reversed(said) if not receipt.takes_back), None)
    if word is not None:
        return ("already", None) if word.proof is Proof.ALREADY else ("failed", word)
    if not transaction.authorizations:
        return "proposed", None
    if transaction.stage is State.APPLYING:
        return "working", None
    # Whoever was handed it and has never said what came of it may have done it.
    return ("unsure", stuck) if step in records.may_stand(transaction) else ("failed", None)


def _last_undo(transaction: InterventionTransaction) -> str:
    return next((undo.restore_id for undo in reversed(transaction.restore_history)), "")


def _cut_short(transaction: InterventionTransaction) -> str:
    """Why the approval ended before everybody had answered, if anybody knows."""

    being_made = InterventionLifecycleState.APPLYING
    ended = (move.reason for move in transaction.transitions if move.from_state == being_made)
    return _CUT_SHORT.get(next(ended, ""), "")


def _reason(said: ActionReceipt, program: str) -> str:
    ours = _IN_OUR_WORDS.get(said.error_code or "")
    return ours.format(program) if ours else _short(said.verification_detail)


# -- the programs -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Doer:
    """Whoever carries out a step."""

    asked: bool
    """It was handed the step. Until then, this is the program that would be asked."""
    there: bool
    """It is connected."""
    since: int
    """When it connected, as far as anybody knows."""
    name: str
    """Empty if it is not there and never said who it is."""
    called: str
    """In a sentence: "Chrome", "the editor", "that VS Code window"."""


def _doer(
    step: ManifestAction, transaction: InterventionTransaction, places: Sequence[Program]
) -> _Doer:
    owner = records.handed_out(transaction).get(step.action_id)
    alike = [program for program in places if program.kind == step.executor]
    here = [program for program in alike if owner in (None, program.id)]
    connected = [program.client for program in here]
    heard = [
        receipt.source_client_type or ""
        for receipt in transaction.receipts
        if receipt.source_client_id == owner
    ]
    name = next((_NAMES[client] for client in connected + heard if client in _NAMES), "")
    called = name or f"the {step.executor}"
    if alike and not connected:
        # Another window or profile of it is there, and cannot help.
        called = f"that {name or step.executor} window"
    since = max((program.since for program in here), default=0)
    return _Doer(owner is not None, bool(here), since, name, called)


def _nobody_for(steps: Iterable[ManifestAction], places: Sequence[Program]) -> str:
    """Which kind of program these steps lack."""

    there = {program.kind for program in places}
    missing = sorted({str(step.executor) for step in steps if step.executor not in there})
    return f"No {' or '.join(missing)} is connected" if missing else ""


def _waiting(transaction: InterventionTransaction, places: Sequence[Program], now: int) -> str:
    """Who has to come back, or to answer, before everything is taken back. Nobody else can
    do it. After it failed, that is an obstacle only if nobody is there to try again.
    """

    undo, missing = transaction.active_restore, _waits_for(transaction)
    if undo is None:
        return ""
    if transaction.stage is State.RESTORING:
        # Whoever has said that it did not work is not waited for any more.
        missing -= {report.step for report in transaction.evidence if report.to == undo.restore_id}
    asked = {
        step.action_id: _doer(step, transaction, places)
        for step in transaction.manifest.body.actions
        if step.action_id in missing
    }
    away = {step for step, doer in asked.items() if not doer.there}
    if transaction.stage is State.RESTORE_FAILED and asked.keys() - away:
        return ""
    if away:
        who = _called(away, transaction, places)
        is_not, it_is = ("isn’t", "it is") if len(who) == 1 else ("aren’t", "they are")
        return f"{listed(who)} {is_not} connected. As soon as {it_is}, this is taken back"
    silent = {
        step
        for step, doer in asked.items()
        # Whoever has just come back needs a moment for the answer, too.
        if abs(now - max(undo.requested_at_unix_ms, doer.since)) >= _A_MOMENT_MS
    }
    if not silent:
        return ""
    who = _called(silent, transaction, places)
    has_not, it_is = ("has not", "It is") if len(who) == 1 else ("have not", "They are")
    return f"{listed(who)} {has_not} answered yet. {it_is} asked again from time to time"


def _called(
    steps: Collection[str], transaction: InterventionTransaction, places: Sequence[Program]
) -> list[str]:
    """Whoever carries out these steps, each named once."""

    doers = (
        _doer(step, transaction, places).called
        for step in transaction.manifest.body.actions
        if step.action_id in steps
    )
    return list(dict.fromkeys(doers))


def _waits_for(transaction: InterventionTransaction) -> frozenset[str]:
    """The steps of the undo under way that nobody has confirmed."""

    undo = transaction.active_restore
    asked = {back.action_id for back in undo.actions} if undo else frozenset()
    return records.may_stand(transaction) & asked


def what_may_stay(transactions: Iterable[InterventionTransaction]) -> tuple[str, ...]:
    """What is left behind if nobody waits any longer for the undos that are open.

    It does not name anything, because whoever asks is about to erase the names.
    """

    left: Counter[tuple[str, str, str]] = Counter()
    for transaction in transactions:
        if transaction.stage not in (State.APPLYING, State.RESTORING, State.RESTORE_FAILED):
            continue
        for step in transaction.manifest.body.actions:
            if step.action_id in records.may_stand(transaction):
                kind = KINDS[step.capability]
                program = _doer(step, transaction, ()).name or f"the {step.executor}"
                left[THINGS[kind], program, _STAYS[kind]] += 1
    return tuple(
        sentence(f"{count(n, thing)} in {program} may stay {how}")
        for (thing, program, how), n in left.items()
    )


# -- names ------------------------------------------------------------------


def _suggested(step: ManifestAction) -> Mapping[str, Any]:
    """The suggestion this step was made from, as it was agreed to."""

    found: Mapping[str, Any] = step.parameters["suggested_action"]
    return found


def _name(step: ManifestAction) -> str:
    """What a person would call it. Whatever has a name of its own keeps that."""

    suggested = _suggested(step)
    target, more = suggested["target"].strip(), suggested["metadata"]
    label = _VERB.sub("", suggested["label"].strip()).strip(" .")
    match step.capability:
        case "search_error":
            # All of it leaves this Mac, so all of it is shown.
            return searched_for(suggested)
        case "highlight_tab":
            name = more.get("tab_title") or label or "that tab"
        case "resume_last_active_file":
            path, _, line = target.rpartition(":")
            name = _spot(path, line) if path and line.isdecimal() else _spot(target)
        case "open_workspace_file":
            name = _spot(more["path"], str(more["line"]))
        case _:
            name = label or _site(step)
    return _short(str(name))


def _spot(path: str, line: str = "") -> str:
    """"parser.py, line 88"."""

    name = path.rsplit("/", 1)[-1]
    return f"{name}, line {line}" if line else name


def _site(step: ManifestAction) -> str:
    """The real name of the site, whatever the suggestion calls it.

    A letter that only looks like one of ours gives itself away.
    """

    suggested = _suggested(step)
    tab = step.capability == "highlight_tab"
    try:
        parts = urlsplit(suggested["metadata"].get("site", "") if tab else suggested["target"])
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return ""
    name = ".".join(
        part if part.isascii() else f"xn--{part.encode('punycode').decode()}"
        for part in host.split(".")
    )
    return f"{name}:{port}" if port else name


def _facts(text: str) -> tuple[str, ...]:
    """One sentence each. A stop inside a name has no space behind it."""

    return tuple(part for part in re.split(r"(?<=[.!?])\s+(?=[^\sa-z])", text.strip()) if part)


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LONGEST else f"{text[: LONGEST - 1].rstrip()}…"
