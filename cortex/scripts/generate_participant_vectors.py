"""Write the stories that hold every participant to the same behaviour.

Usage::

    python -m cortex.scripts.generate_participant_vectors           # write
    python -m cortex.scripts.generate_participant_vectors --check   # fail if a file is out of date

A browser, an editor and the Python reference each carry out commands to do and
to undo. ``contracts/participant`` holds the frames a daemon would send them,
built by the daemon's own schema, and short stories told with those frames, which
are written in ``participant_stories.py``. ``contracts/participant/README.md``
explains how to play one. ``times.json`` beside them has the two numbers of
``countermand`` that an extension has to know.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.participant import WORD_HOLDS_MS
from pydantic import ValidationError

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction, UIPlan
from cortex.libs.schemas.intervention_transaction import (
    ActionAuthorization,
    ActionManifest,
    InterventionApplyCommand,
    InterventionRestoreCommand,
    ManifestAction,
    RestoreAction,
)
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts.participant_stories import (
    AHEAD_MS,
    ASKED_BACK_MS,
    DAY_MS,
    LET_GO_MS,
    PERMISSION_MS,
    SEARCHES,
    STILL_KNOWN_MS,
    STORIES,
    TEXTS,
    Json,
)
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.manifest import CAPABILITIES, build_action_manifest

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "participant"
FORMAT = "cortex/participant/1"

WALL = 1_900_000_000_000
MONO = 15_000_000_000
AWAKE_MS = 180 * DAY_MS
"""In nanoseconds this is more than a number in JavaScript can hold exactly."""
COORDINATORS = {"A": UUID(int=0xA), "B": UUID(int=0xB)}
INSTANCE = "participant_under_test_01"
SOMEBODY_ELSE = "somebody_else_000000001"
WORKSPACE = "/workspace"


@dataclass(frozen=True)
class Surface:
    """What one kind of participant can do, and how that is undone."""

    executor: Literal["browser", "editor"]
    capability: str
    reverse: str
    target: str
    other: str
    """What a second change is about, while the first one stands."""


SURFACES = (
    Surface(
        "browser", "open_url", "close_created_tab",
        "https://example.com/reference", "https://example.com/another",
    ),
    Surface(
        "editor", "resume_last_active_file", "restore_active_file",
        f"{WORKSPACE}/target.ts:4", f"{WORKSPACE}/other.ts:2",
    ),
)


# -- frames --------------------------------------------------------------------


def _mono(wall: int) -> int:
    """What the other clock of a coordinator says at this moment."""

    return MONO + (wall - WALL) * 1_000_000


def _manifest(
    surface: Surface, intervention: str, action: str, boot: UUID, wall: int, mono: int
) -> ActionManifest:
    suggested: Json = {
        "action_id": action,
        "action_type": surface.capability,
        "tab_index": None,
        "target": surface.target,
        "label": "Open the reference",
        "reason": "It explains the error",
        "category": "recommended",
        "reversible": True,
        "group_id": None,
        "metadata": {},
        "catalog_id": None,
    }
    return ActionManifest.create(
        intervention_id=intervention,
        created_at_unix_ms=wall - 1_000,
        created_at_mono_ns=mono - 1_000_000_000,
        boot_id=boot,
        actions=[
            ManifestAction.from_parameters(
                action_id=action,
                ordinal=0,
                executor=surface.executor,
                capability=surface.capability,
                parameters={"suggested_action": suggested},
                reverse_capability=surface.reverse,
                workspace_mutation=True,
                required_consent_level=3,
                source="suggested_action",
            )
        ],
    )


def _do(
    surface: Surface,
    grant: str,
    *,
    intervention: str = "iv-1",
    action: str = "act-1",
    coordinator: str = "A",
    revision: int = 5,
    wall: int = WALL,
    mono: int | None = None,
    agreed: tuple[str, str, str] = ("user_confirmed", "desktop", "desktop_shell"),
) -> Json:
    """``agreed`` says how somebody has agreed to it, on which surface, and which one that was."""

    boot, mono = COORDINATORS[coordinator], _mono(wall) if mono is None else mono
    manifest = _manifest(surface, intervention, action, boot, wall, mono)
    kind, where, which = agreed
    authorization = ActionAuthorization(
        authorization_id=grant,
        authorization_request_id=f"req-{grant}",
        intervention_id=intervention,
        manifest_sha256=manifest.manifest_sha256,
        authorized_action_ids=(action,),
        consent_revision=revision,
        authorization_kind=kind,
        source_surface=where,
        source_client_id=which,
        requester_boot_id=boot,
        issued_at_unix_ms=wall,
        issued_at_mono_ns=mono,
        expires_at_unix_ms=wall + PERMISSION_MS,
        ttl_ms=PERMISSION_MS,
        boot_id=boot,
        nonce=(grant.replace("-", "") * 32)[:32],
    )
    command = InterventionApplyCommand(
        manifest=manifest, authorization=authorization, actions=manifest.body.actions
    )
    return {"type": "INTERVENTION_APPLY", "payload": command.model_dump(mode="json")}


def _undo(
    surface: Surface,
    name: str,
    *,
    of: str = "grant-1",
    intervention: str = "iv-1",
    action: str = "act-1",
    why: str = "user_undo",
    inverse: str = "{}",
    owner: str = INSTANCE,
    coordinator: str = "A",
    wall: int = WALL + ASKED_BACK_MS,
    mono: int | None = None,
) -> Json:
    boot, mono = COORDINATORS[coordinator], _mono(wall) if mono is None else mono
    manifest = _manifest(surface, intervention, action, boot, wall, mono)
    command = InterventionRestoreCommand(
        restore_id=name,
        intervention_id=intervention,
        manifest_sha256=manifest.manifest_sha256,
        reason=why,
        requested_at_unix_ms=wall,
        requested_at_mono_ns=mono,
        boot_id=boot,
        actions=(
            RestoreAction(
                action_id=action,
                executor=surface.executor,
                reverse_capability=surface.reverse,
                inverse_payload_json=inverse,
                original_authorization_id=of,
                owner_client_instance_id=owner,
            ),
        ),
    )
    return {"type": "INTERVENTION_RESTORE", "payload": command.model_dump(mode="json")}


def _kept(surface: Surface) -> Json:
    manifest = _manifest(surface, "iv-1", "act-1", COORDINATORS["A"], WALL, MONO)
    payload = {
        "intervention_id": "iv-1",
        "authorization_id": "grant-1",
        "manifest_sha256": manifest.manifest_sha256,
        "state": "kept",
        "receipt_results": [],
    }
    return {"type": "INTERVENTION_TRANSACTION_STATE", "payload": payload}


def _elsewhere(value: Any) -> Any:
    """The same with another page in it, and with whatever digest it had before."""

    return json.loads(json.dumps(value).replace("reference", "elsewhere"))


def _frames(surface: Surface) -> dict[str, Json]:
    swapped = _do(surface, "grant-1")
    swapped["payload"]["actions"] = _elsewhere(swapped["payload"]["actions"])
    another = replace(surface, target=f"{surface.target}0")
    other = replace(surface, target=surface.other)
    own_kind = "vscode" if surface.executor == "editor" else "browser"
    ahead = WALL + AHEAD_MS
    frames = {
        "do": _do(surface, "grant-1"),
        "do, under another permission": _do(surface, "grant-9", wall=WALL + 1_000),
        "do, another change under the same permission": _do(another, "grant-1"),
        "do, tampered with": _elsewhere(_do(surface, "grant-1")),
        "do, with another step than was approved": swapped,
        "do, agreed to elsewhere": _do(
            surface, "grant-1", agreed=("user_confirmed", own_kind, SOMEBODY_ELSE)
        ),
        "do, though nobody agreed": _do(
            surface, "grant-1", agreed=("research_autonomous", "daemon", "daemon")
        ),
        "do something else": _do(
            other, "grant-2", intervention="iv-2", action="act:2", wall=WALL + 2_000
        ),
        "do something else, four weeks later": _do(
            other, "grant-8", intervention="iv-8", action="act:2", wall=WALL + STILL_KNOWN_MS
        ),
        "do something else, a month later": _do(
            other, "grant-9", intervention="iv-9", action="act:2", wall=WALL + LET_GO_MS
        ),
        "do, under older consent": _do(
            surface, "grant-3", intervention="iv-3", revision=2, wall=WALL + 3_000
        ),
        "do, from another coordinator": _do(
            surface, "grant-4", intervention="iv-4", coordinator="B"
        ),
        "do, in ten days": _do(surface, "grant-5", intervention="iv-5", wall=ahead),
        "do, once the clock is right again": _do(
            surface, "grant-6", intervention="iv-6", mono=_mono(ahead + PERMISSION_MS + 1_000)
        ),
        "do, half a year after the Mac was started": _do(
            surface, "grant-7", intervention="iv-7", mono=_mono(WALL + AWAKE_MS)
        ),
        "undo": _undo(surface, "undo-1"),
        "undo, by another command": _undo(surface, "undo-2"),
        "undo, because it failed as a whole": _undo(surface, "undo-1", why="partial_compensation"),
        "undo, though nobody asked": _undo(surface, "undo-1", why="startup_recovery"),
        "undo, with an inverse of its own": _undo(
            surface, "undo-1", inverse='{"tabId":1,"url":"https://person.example/"}'
        ),
        "undo, of another permission": _undo(surface, "undo-9", of="grant-9"),
        "undo, for somebody else": _undo(surface, "undo-1", owner=SOMEBODY_ELSE),
        "undo, from another coordinator": _undo(
            surface, "undo-4", of="grant-4", intervention="iv-4", coordinator="B"
        ),
        "undo, in ten days": _undo(
            surface, "undo-5", of="grant-5", intervention="iv-5", wall=ahead + ASKED_BACK_MS
        ),
        "undo, half a year after the Mac was started": _undo(
            surface, "undo-7", of="grant-7", intervention="iv-7", mono=_mono(WALL + AWAKE_MS) + 1_000
        ),
        "kept": _kept(surface),
        "forget everything": {"type": MessageType.FORGET_EVERYTHING.value, "payload": {}},
    }
    if surface.executor == "browser":
        search = replace(surface, capability="search_error", target="TypeError in split\nat line 88")
        frames["do, search for two lines"] = _do(search, "grant-1")
    return frames


SUGGESTED: dict[str, Json] = {
    "open_url": {"target": "https://example.com/reference"},
    "search_error": {"target": "TypeError in split"},
    "highlight_tab": {
        "metadata": {"tab_id": 7, "page": "0123456789abcdef", "tab_title": "Reference"}
    },
    "resume_last_active_file": {"target": "/elsewhere/target.ts:4"},
    "open_workspace_file": {
        "target": "src/target.ts",
        "metadata": {"repository": "github.com/example/project", "path": "src/target.ts", "line": 4},
    },
}
"""What a suggestion of each kind names."""


def _everything() -> Json:
    """The list the daemon would send if it suggested one change of every kind it knows."""

    plan = InterventionPlan(
        intervention_id="iv-everything",
        level="overlay_only",
        situation_summary="The same error appears again and again.",
        headline="Everything that can be done",
        primary_focus="The failing test",
        micro_steps=["Read the page"],
        ui_plan=UIPlan(show_overlay=True, intervention_type="overlay_only"),
        suggested_actions=[
            SuggestedAction(action_id=kind, action_type=kind, label="Do it", **SUGGESTED[kind])
            for kind in CAPABILITIES
        ],
    )
    clock = FakeClock(wall_unix_ms=WALL, mono_ns=MONO, _boot_id=COORDINATORS["A"])
    manifest = build_action_manifest(plan, consent_policy=ConsentPolicy(), clock=clock)
    return manifest.model_dump(mode="json")


def _can_be_searched_for(words: str) -> bool:
    """What the daemon's own schema says about it, and whether it leaves anything of them."""

    try:
        search = SuggestedAction(action_type="search_error", target=words, label="Search")
    except ValidationError:
        return False
    return bool(search.target)


def render(surface: Surface) -> str:
    document = {
        "format": FORMAT,
        "surface": surface.executor,
        "instance": INSTANCE,
        "workspace": WORKSPACE,
        "wall": WALL,
        "coordinators": {name: str(boot) for name, boot in COORDINATORS.items()},
        "frames": _frames(surface),
        "everything": _everything(),
        "texts": [{"said": said, "written": written} for said, written in TEXTS.items()],
        "searches": [{"words": words, "good": _can_be_searched_for(words)} for words in SEARCHES],
        "stories": [
            {"name": story.name, "why": story.why, "moves": list(story.moves)}
            for story in STORIES
            if story.only in (None, surface.executor)
        ],
    }
    text = _json(document)
    for end in "\x85\u2028\u2029":
        # No program that shows this file should take it for the end of a line.
        text = text.replace(end, f"\\u{ord(end):04x}")
    # Half of a character has no bytes. JSON has a way to write it all the same.
    return text.encode("utf-8", "backslashreplace").decode()


def render_times() -> str:
    """How long things count, for the participants that are not written in Python."""

    return _json(
        {
            "format": "cortex/participant-times/1",
            "word_holds_ms": WORD_HOLDS_MS,
            "let_go_after_ms": LET_GO_AFTER_MS,
        }
    )


def _json(document: Json) -> str:
    return json.dumps(document, indent=1, ensure_ascii=False) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing; fail on a difference")
    check = parser.parse_args(argv).check
    files = {f"{surface.executor}.json": render(surface) for surface in SURFACES}
    files["times.json"] = render_times()
    stale = []
    for name, text in files.items():
        path = CONTRACTS / name
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        stale.append(path)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    for path in stale:
        print(f"{'out of date' if check else 'wrote'}: {path.relative_to(CONTRACTS.parents[1])}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
