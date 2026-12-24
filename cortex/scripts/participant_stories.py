"""What happens to a participant in ``contracts/participant``, move by move.

The frames these stories name are built by ``generate_participant_vectors``, which also
writes both down. ``contracts/participant/README.md`` explains the moves.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

MINUTE_MS = 60_000
DAY_MS = 24 * 60 * MINUTE_MS

PERMISSION_MS = 30_000
ASKED_BACK_MS = 5_000
"""So long after the change was granted somebody wants it back."""
REMEMBERED_MS = ASKED_BACK_MS + 5 * MINUTE_MS
"""An undo that has found nothing is remembered until no permission from before it
can be good any more. The longest lasts five minutes."""
AHEAD_MS = 10 * DAY_MS
STILL_KNOWN_MS = 27 * DAY_MS
"""The desk may ask for something back for four weeks."""
LET_GO_MS = 31 * DAY_MS
"""After thirty days a participant does not know any more how to undo it."""

Json = dict[str, Any]

STEP = "iv-1:act-1"

MADE: Json = {"phase": "apply", "status": "succeeded", "inverse": {}, "disposition": None}
UNMADE = {"phase": "apply", "status": "failed", "inverse": {"noEffect": True}}
UNSURE = {"phase": "apply", "status": "failed", "inverse": {"cortexEffectMayExist": True}}
UNDONE = {"phase": "restore", "status": "succeeded", "disposition": "undone"}
COMPENSATED = {**UNDONE, "phase": "compensate"}
FAILED = {"phase": "restore", "status": "failed", "disposition": None}
GONE = {"phase": "restore", "status": "already_complete", "disposition": "gone"}
NOTHING = {**GONE, "disposition": "nothing"}
LEFT = {**GONE, "disposition": "left"}
AGAIN = {"again": True}


def _expect(*says: Json, standing: int, made: int, **more: Any) -> Json:
    """What was said since the last look, and what a person would find now."""

    return {"expect": {"says": list(says), "standing": standing, "made": made, **more}}


def _phase(phase: str) -> dict[str, str]:
    return {STEP: phase}


@dataclass(frozen=True)
class Story:
    name: str
    why: str
    moves: Sequence[Json]
    only: str | None = None
    """The surface that can be asked for this, if the other cannot."""


STORIES = (
    Story(
        "do, then undo",
        "The ordinary story. When it is over, the journal is empty.",
        [
            {"deliver": "do"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
            {"confirm": "latest"},
            {"deliver": "undo"},
            _expect(UNDONE, standing=0, made=1, journal=_phase("undone")),
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(standing=0, made=1, entries=0),
        ],
    ),
    Story(
        "two changes at once",
        "What happens to one change does not touch the other.",
        [
            {"deliver": "do"},
            {"deliver": "do something else"},
            _expect(MADE, {**MADE, "action_id": "act:2"}, standing=2, made=2),
            {"deliver": "undo"},
            _expect(
                UNDONE, standing=1, made=2, journal={**_phase("undone"), "iv-2:act:2": "done"}
            ),
        ],
    ),
    # -- late, early and twice
    Story(
        "an undo that arrives first counts",
        "Paths do not keep order. The late original is refused, and answered with the latest word.",
        [
            {"deliver": "undo, because it failed as a whole"},
            _expect(
                {**NOTHING, "phase": "compensate"},
                standing=0, made=0, journal=_phase("void"),
            ),
            {"deliver": "do"},
            _expect(AGAIN, standing=0, made=0),
        ],
    ),
    Story(
        "the same command twice",
        "It is made once, and reported in the same words.",
        [
            {"deliver": "do"},
            _expect(MADE, standing=1, made=1),
            {"deliver": "do"},
            _expect(AGAIN, standing=1, made=1),
        ],
    ),
    Story(
        "the same undo twice",
        "It is taken back once, and reported in the same words.",
        [
            {"deliver": "do"},
            {"deliver": "undo"},
            _expect(MADE, UNDONE, standing=0, made=1),
            {"deliver": "undo"},
            _expect(AGAIN, standing=0, made=1),
        ],
    ),
    Story(
        "another undo afterwards",
        "A new command gets an answer of its own.",
        [
            {"deliver": "do"},
            {"deliver": "undo"},
            _expect(MADE, UNDONE, standing=0, made=1),
            {"deliver": "undo, by another command"},
            _expect(GONE, standing=0, made=1),
        ],
    ),
    Story(
        "a duplicate after the confirmed undo",
        "The permission is still good, so the entry about it must still be there.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"deliver": "undo"},
            {"confirm": "latest"},
            _expect(MADE, UNDONE, standing=0, made=1),
            {"deliver": "do"},
            _expect(AGAIN, standing=0, made=1),
        ],
    ),
    # -- time
    Story(
        "a change that nobody has asked back yet",
        "Its report is confirmed and its permission has ended, and still the way back is known.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, standing=1, made=1, entries=1, journal=_phase("done")),
            {"deliver": "undo"},
            _expect(UNDONE, standing=0, made=1),
        ],
    ),
    Story(
        "a permission that has ended",
        "Nothing is done and nothing is said. The coordinator has a deadline of its own.",
        [{"wait": PERMISSION_MS}, {"deliver": "do"}, _expect(standing=0, made=0, entries=0)],
    ),
    Story(
        "a permission that has ended, and then the clock is set back",
        "By this clock it is good again. But it was seen after its end, and is over for good.",
        [
            {"wait": PERMISSION_MS},
            {"deliver": "do"},
            _expect(standing=0, made=0, entries=0),
            {"wait": -PERMISSION_MS},
            {"deliver": "do"},
            _expect(standing=0, made=0, entries=0),
            {"deliver": "do something else"},
            _expect({**MADE, "action_id": "act:2"}, standing=1, made=1),
        ],
    ),
    Story(
        "the clock is set back after everything was forgotten",
        "By this clock the permission is good again. But its coordinator has said more since.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"deliver": "undo"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, UNDONE, standing=0, made=1, entries=0),
            {"wait": -PERMISSION_MS},
            {"deliver": "do"},
            _expect(standing=0, made=1),
        ],
    ),
    Story(
        "the same, and a restart in between",
        "Meeting the same coordinator again is not meeting another one.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"deliver": "undo"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, UNDONE, standing=0, made=1, entries=0),
            {"restart": "A"},
            {"wait": -PERMISSION_MS},
            {"deliver": "do"},
            _expect(standing=0, made=1),
        ],
    ),
    Story(
        "the clock ran ahead, and is set right",
        "What was forgotten under the wrong time does not shut out what is granted afterwards, "
        "and is itself not good for ten days more.",
        [
            {"wait": AHEAD_MS},
            {"deliver": "do, in ten days"},
            {"deliver": "undo, in ten days"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, UNDONE, standing=0, made=1, entries=0),
            {"wait": -AHEAD_MS - PERMISSION_MS},
            {"deliver": "do, once the clock is right again"},
            _expect(MADE, standing=1, made=2),
            {"deliver": "do, in ten days"},
            _expect(standing=1, made=2),
        ],
    ),
    Story(
        "an undo that came early, and an original that comes very late",
        "The undo does not say when the permission has ended. That it was asked for later is enough.",
        [
            {"deliver": "undo"},
            {"confirm": "latest"},
            {"wait": REMEMBERED_MS},
            {"connect": "A"},
            _expect(NOTHING, standing=0, made=0, entries=0),
            {"wait": -REMEMBERED_MS},
            {"deliver": "do"},
            _expect(standing=0, made=0),
        ],
    ),
    Story(
        "an undo overtakes the greeting of its coordinator",
        "It is booked to whoever has asked for it, and not to whoever speaks at the moment.",
        [
            {"deliver": "undo, from another coordinator"},
            {"confirm": "latest"},
            {"wait": REMEMBERED_MS},
            {"connect": "A"},
            _expect(NOTHING, standing=0, made=0, entries=0),
            {"wait": -REMEMBERED_MS},
            {"connect": "B"},
            {"deliver": "do, from another coordinator"},
            _expect(standing=0, made=0),
        ],
    ),
    Story(
        "an old greeting arrives once more",
        "How far a coordinator had come is remembered, also while another one speaks.",
        [
            {"deliver": "do"},
            {"deliver": "undo"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, UNDONE, AGAIN, standing=0, made=1, entries=0),
            {"connect": "B"},
            {"connect": "A"},
            {"wait": -PERMISSION_MS},
            {"deliver": "do"},
            _expect(standing=0, made=1),
        ],
    ),
    Story(
        "the Mac has been awake for half a year",
        "Its clock counts nanoseconds, and has passed what a number in JavaScript can hold exactly.",
        [
            {"deliver": "do, half a year after the Mac was started"},
            {"deliver": "undo, half a year after the Mac was started"},
            _expect(MADE, UNDONE, standing=0, made=1),
        ],
    ),
    Story(
        "one connection, for a long time",
        "What is over is forgotten also if nobody confirms anything and nobody connects anew.",
        [
            {"deliver": "do"},
            {"deliver": "undo"},
            {"wait": AHEAD_MS},
            {"deliver": "do, in ten days"},
            _expect(MADE, UNDONE, MADE, standing=1, made=2, entries=1),
        ],
    ),
    Story(
        "the clock ran ahead for a while",
        "What the last coordinator granted under a wrong clock does not shut out the next one.",
        [
            {"wait": AHEAD_MS},
            {"deliver": "do, in ten days"},
            {"deliver": "undo, in ten days"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, UNDONE, standing=0, made=1, entries=0),
            {"wait": -AHEAD_MS - PERMISSION_MS},
            {"connect": "B"},
            {"deliver": "do, from another coordinator"},
            _expect(MADE, standing=1, made=2),
        ],
    ),
    Story(
        "a command from another coordinator",
        "The coordinator that granted it is gone, or not the one that speaks here.",
        [
            {"deliver": "do, from another coordinator"},
            _expect(standing=0, made=0, entries=0),
        ],
    ),
    # -- what a command cannot do
    Story(
        "the report was lost",
        "The coordinator knows nothing that could undo it. The journal does.",
        [
            {"deliver": "do"},
            _expect(MADE, standing=1, made=1),
            {"deliver": "undo"},
            _expect(UNDONE, standing=0, made=1),
        ],
    ),
    Story(
        "a command with an inverse of its own",
        "Nothing in a command says how to undo anything.",
        [
            {"deliver": "do"},
            _expect(MADE, standing=1, made=1),
            {"deliver": "undo, with an inverse of its own"},
            _expect(UNDONE, standing=0, made=1, untouched=True),
        ],
    ),
    Story(
        "another permission for a known step",
        "The step belongs to the permission that is known. Whatever was said about the other one "
        "could turn out wrong once this one is forgotten, so nothing is.",
        [
            {"deliver": "do"},
            {"deliver": "do, under another permission"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
        ],
    ),
    Story(
        "another change under a known permission",
        "It has the right name and another content. The answer would go to the right one.",
        [
            {"deliver": "do"},
            {"deliver": "do, another change under the same permission"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
        ],
    ),
    Story(
        "an undo of another permission",
        "The change stays, and nothing is said about it.",
        [
            {"deliver": "do"},
            {"deliver": "undo, of another permission"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
        ],
    ),
    Story(
        "a command for somebody else",
        "It is not ours to answer.",
        [
            {"deliver": "do"},
            {"deliver": "undo, for somebody else"},
            _expect(MADE, standing=1, made=1),
        ],
    ),
    Story(
        "a command that was tampered with",
        "Nothing in it can be trusted, not even whom to answer.",
        [
            {"deliver": "do, tampered with"},
            {"deliver": "do, with another step than was approved"},
            _expect(standing=0, made=0, entries=0),
        ],
    ),
    Story(
        "somebody has agreed to it in another window",
        "An approval counts for the suggestion, and not for the place where the button was pressed.",
        [
            {"deliver": "do, agreed to elsewhere"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
        ],
    ),
    Story(
        "nobody has agreed to it",
        "What a coordinator allows itself is no permission.",
        [
            {"deliver": "do, though nobody agreed"},
            _expect(standing=0, made=0, entries=0),
        ],
    ),
    # -- reasons not to
    Story(
        "a search in two lines",
        "What is searched for leaves this Mac, so it is one line that somebody has read on a card.",
        [
            {"deliver": "do, search for two lines"},
            _expect({**UNMADE, "error_code": "cannot_prepare"}, standing=0, made=0),
        ],
        only="browser",
    ),
    Story(
        "this participant says no",
        "That is its answer for good, even if a moment later it would be allowed.",
        [
            {"allow": False},
            {"deliver": "do"},
            _expect({**UNMADE, "error_code": "execution_mode_denied"}, standing=0, made=0),
            {"allow": True},
            {"deliver": "do"},
            _expect(AGAIN, standing=0, made=0),
        ],
    ),
    Story(
        "consent was withdrawn meanwhile",
        "A permission given under older consent than this participant knows of is refused.",
        [
            {"consent": 5},
            {"deliver": "do, under older consent"},
            _expect({**UNMADE, "error_code": "consent_withdrawn"}, standing=0, made=0),
        ],
    ),
    # -- dying
    Story(
        "dies before writing anything down",
        "Nothing happened, so nothing is claimed. The later undo finds nothing.",
        [
            {"die": {"before": "begin"}},
            {"deliver": "do"},
            {"restart": "A"},
            _expect(standing=0, made=0, entries=0),
            {"deliver": "undo"},
            _expect(NOTHING, standing=0, made=0),
        ],
    ),
    Story(
        "dies after writing it down, before acting",
        "It looks, and says so at the next connection instead of at the deadline.",
        [
            {"die": {"after": "begin"}},
            {"deliver": "do"},
            {"restart": "A"},
            _expect(UNMADE, standing=0, made=0, journal=_phase("failed")),
            {"deliver": "undo"},
            {"deliver": "undo, by another command"},
            # It was never there, so nobody says that it is gone.
            _expect(NOTHING, NOTHING, standing=0, made=0, journal=_phase("failed")),
        ],
    ),
    Story(
        "dies after acting, before writing it down",
        "Something may stand, so it says that. The undo finds it and removes it.",
        [
            {"die": {"after": "make"}},
            {"deliver": "do"},
            {"restart": "A"},
            _expect(UNSURE, standing=1, made=1, journal=_phase("begun")),
            {"deliver": "undo"},
            _expect(UNDONE, standing=0, made=1),
        ],
    ),
    Story(
        "dies before the outcome is written",
        "The outcome and the report about it are one write: both survive, or neither.",
        [
            {"die": {"before": "finish"}},
            {"deliver": "do"},
            {"restart": "A"},
            _expect(UNSURE, standing=1, made=1),
        ],
    ),
    Story(
        "dies after the outcome is written, before sending",
        "The report survived with the outcome. It is repeated until it is confirmed.",
        [
            {"die": {"after": "finish"}},
            {"deliver": "do"},
            {"restart": "A"},
            _expect(MADE, standing=1, made=1),
            {"connect": "A"},
            _expect(AGAIN, standing=1, made=1),
            {"confirm": "latest"},
            {"connect": "A"},
            _expect(standing=1, made=1),
        ],
    ),
    Story(
        "dies after undoing, before writing it down",
        "The second attempt finds that it is gone.",
        [
            {"deliver": "do"},
            {"die": {"after": "undo"}},
            {"deliver": "undo"},
            {"restart": "A"},
            {"deliver": "undo"},
            _expect(MADE, AGAIN, GONE, standing=0, made=1),
        ],
    ),
    Story(
        "dies after the undo is written, before sending",
        "It is repeated at the next connection, and the same command gets the same words.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"die": {"after": "close"}},
            {"deliver": "undo"},
            {"restart": "A"},
            _expect(MADE, UNDONE, standing=0, made=1),
            {"deliver": "undo"},
            _expect(AGAIN, standing=0, made=1),
        ],
    ),
    # -- being believed
    Story(
        "an answer meant for others",
        "A broadcast that repeats none of its reports confirms none of them.",
        [
            {"deliver": "do"},
            {"confirm": "somebody else's"},
            {"connect": "A"},
            _expect(MADE, AGAIN, standing=1, made=1),
        ],
    ),
    Story(
        "an undo that fails, then works",
        "The answer to the first report does not silence the second.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"obstacles": 1},
            {"deliver": "undo"},
            _expect(MADE, FAILED, standing=1, made=1),
            {"deliver": "undo"},
            _expect(UNDONE, standing=0, made=1),
            {"confirm": "earlier"},
            {"connect": "A"},
            _expect(AGAIN, standing=0, made=1),
            {"confirm": "latest"},
            {"connect": "A"},
            _expect(standing=0, made=1),
        ],
    ),
    Story(
        "the same obstacle twice",
        "It is no news, so it takes no new number.",
        [
            {"deliver": "do"},
            {"obstacles": 2},
            {"deliver": "undo"},
            _expect(MADE, FAILED, standing=1, made=1),
            {"deliver": "undo"},
            _expect(AGAIN, standing=1, made=1),
        ],
    ),
    Story(
        "an undo that worked is forgotten before anybody heard of it",
        "The answer from an empty memory is final, and outranks the failure reported before.",
        [
            {"deliver": "do"},
            {"obstacles": 1},
            {"deliver": "undo"},
            {"deliver": "undo"},
            _expect(MADE, {**FAILED, "attempt": 2}, {**UNDONE, "attempt": 3}, standing=0, made=1),
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(AGAIN, standing=0, made=1, entries=0),
            {"deliver": "undo"},
            _expect({**NOTHING, "attempt": 100}, standing=0, made=1),
        ],
    ),
    # -- whose is it now?
    Story(
        "the person has made it their own",
        "What somebody else has changed since stays, and the story still ends.",
        [
            {"deliver": "do"},
            {"person": "makes it their own"},
            {"deliver": "undo"},
            _expect(MADE, LEFT, standing=1, made=1, journal=_phase("left")),
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(AGAIN, standing=1, made=1, entries=1),
            {"confirm": "latest"},
            {"wait": LET_GO_MS},
            {"connect": "A"},
            _expect(standing=1, made=1, entries=0),
        ],
    ),
    Story(
        "it was left, everybody knows that, and the same undo comes once more",
        "That there was nothing to take back would not be true. So what was left is known for as "
        "long as somebody may ask for it.",
        [
            {"deliver": "do"},
            {"person": "makes it their own"},
            {"deliver": "undo"},
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(MADE, LEFT, standing=1, made=1, entries=1),
            {"deliver": "undo"},
            _expect({**LEFT, "attempt": 3}, standing=1, made=1, journal=_phase("left")),
        ],
    ),
    Story(
        "the approval failed as a whole",
        "What was approved together is put back together, at once and without asking.",
        [
            {"deliver": "do"},
            {"deliver": "undo, because it failed as a whole"},
            _expect(MADE, COMPENSATED, standing=0, made=1, journal=_phase("undone")),
        ],
    ),
    Story(
        "nobody asked, and the person is reading it",
        "A restart or a timer is no reason to take away what somebody is using.",
        [
            {"deliver": "do"},
            {"person": "reads it"},
            {"wait": 20_000},
            {"deliver": "undo, though nobody asked"},
            _expect(MADE, LEFT, standing=1, made=1, journal=_phase("left")),
        ],
    ),
    Story(
        "the person asks, although they are reading it",
        "Being asked is reason enough, as long as it is still what was opened. Their word holds "
        "for ten minutes: it may take a while until it arrives.",
        [
            {"deliver": "do"},
            {"person": "reads it"},
            {"wait": ASKED_BACK_MS + 9 * MINUTE_MS},
            {"deliver": "undo"},
            _expect(MADE, UNDONE, standing=0, made=1, journal=_phase("undone")),
        ],
    ),
    Story(
        "the person asked, and that was a while ago",
        "Who knows what they would say now? An undo that comes this late is one like any other, and "
        "what is in use stays.",
        [
            {"deliver": "do"},
            {"person": "reads it"},
            {"wait": ASKED_BACK_MS + 11 * MINUTE_MS},
            {"deliver": "undo"},
            _expect(MADE, LEFT, standing=1, made=1, journal=_phase("left")),
        ],
    ),
    Story(
        "the person asks at a time that is still to come",
        "Somebody has set the clock back since. Nobody can tell how long ago they asked, so it does "
        "not count as a moment ago.",
        [
            {"deliver": "do"},
            {"person": "reads it"},
            {"wait": -60 * MINUTE_MS},
            {"deliver": "undo"},
            _expect(MADE, LEFT, standing=1, made=1, journal=_phase("left")),
        ],
    ),
    Story(
        "the person closed it",
        "Gone is gone.",
        [
            {"deliver": "do"},
            {"person": "closes it"},
            {"deliver": "undo"},
            _expect(MADE, GONE, standing=0, made=1, journal=_phase("undone")),
        ],
    ),
    Story(
        "kept for good",
        "Once the coordinator no longer offers the undo, the step is let go, and a late undo "
        "leaves it alone.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"deliver": "kept"},
            _expect(MADE, standing=1, made=1, journal=_phase("left")),
            {"deliver": "undo"},
            _expect(LEFT, standing=1, made=1),
            {"confirm": "latest"},
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            _expect(standing=1, made=1, entries=1),
            {"deliver": "undo, by another command"},
            _expect({**LEFT, "attempt": 3}, standing=1, made=1),
            {"confirm": "latest"},
            {"wait": LET_GO_MS},
            {"connect": "A"},
            _expect(standing=1, made=1, entries=0),
        ],
    ),
    Story(
        "kept for good, although nobody can tell if it was made",
        "What the person has put away is over, also if the participant has died over it.",
        [
            {"die": {"after": "make"}},
            {"deliver": "do"},
            {"restart": "A"},
            {"confirm": "latest"},
            {"deliver": "kept"},
            _expect(UNSURE, standing=1, made=1, journal=_phase("left")),
            {"wait": PERMISSION_MS},
            {"connect": "A"},
            {"deliver": "undo"},
            _expect(LEFT, standing=1, made=1, entries=1),
        ],
    ),
    # -- letting go
    Story(
        "somebody asks for it after four weeks",
        "The desk may do that, because its own story can take as long. The way back is still known.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"wait": STILL_KNOWN_MS},
            {"connect": "A"},
            {"deliver": "do something else, four weeks later"},
            {"deliver": "undo"},
            _expect(
                MADE, {**MADE, "action_id": "act:2"}, UNDONE,
                standing=1, made=2, journal=_phase("undone"),
            ),
        ],
    ),
    Story(
        "nobody has said that it is kept, and a month is over",
        "A journal must not grow for ever, so the way back is thrown away. But not as soon as the "
        "coordinator is there again: the undo that has waited for this participant comes next.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"wait": LET_GO_MS},
            {"connect": "A"},
            _expect(MADE, standing=1, made=1, journal=_phase("done")),
            {"deliver": "do something else, a month later"},
            _expect({**MADE, "action_id": "act:2"}, standing=2, made=2, journal=_phase("left")),
            {"confirm": "latest"},
            {"deliver": "undo"},
            # That there was nothing would not be true, and 100 is the number of who knows nothing.
            _expect({**LEFT, "attempt": 2}, standing=2, made=2, journal=_phase("left")),
            {"confirm": "latest"},
            {"wait": LET_GO_MS},
            {"connect": "A"},
            _expect(standing=2, made=2, entries=1),
        ],
    ),
    Story(
        "the person wants everything forgotten",
        "Nothing is left of it. But what was granted before that is not good any more either.",
        [
            {"deliver": "do"},
            {"confirm": "latest"},
            {"deliver": "forget everything"},
            _expect(MADE, standing=1, made=1, entries=0),
            {"deliver": "do"},
            _expect(standing=1, made=1, entries=0),
        ],
    ),
    # -- memory
    Story(
        "part of the memory is unreadable",
        "What was lost may have been a refusal or a change. Nothing old is done again, and nothing "
        "is claimed that nobody can know, also after the next restart.",
        [
            {"deliver": "do"},
            _expect(MADE, standing=1, made=1),
            {"damage": True},
            {"restart": "A"},
            {"deliver": "do"},
            _expect(standing=1, made=1),
            {"restart": "A"},
            {"deliver": "undo"},
            _expect({**FAILED, "error_code": "memory_lost"}, standing=1, made=1),
            {"deliver": "undo, by another command"},
            _expect({**FAILED, "error_code": "memory_lost"}, standing=1, made=1),
        ],
    ),
)

SEARCHES = (
    "TypeError in split",
    "one\ttwo",
    "one\x1ftwo",
    "é" * 200,
    "\U0001f600" * 200,
    "é" * 201,
    "\U0001f600" * 201,
    "",
    " \t\x1f\u3000",
    "\ufeff",
    *(f"one{end}two" for end in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"),
)
"""What can be searched for, and what cannot: one line of at most 200 letters, and not of spaces
alone. A line can end in more ways than one, and there is more than one space. Two languages have
to know all of them."""

TEXTS = {
    "It did not close": "It did not close",
    "": "busy",
    "x" * 501: "x" * 500,
    "x" * 499 + "\U0001f600 and more": "x" * 499 + "\U0001f600",
    "x" * 500 + "\U0001f600": "x" * 500,
    "half a face \ud83d": "half a face \ufffd",
    "\ude00 the wrong way round \ud83d": "\ufffd the wrong way round \ufffd",
}
"""What an effect may say about its trouble, and what a receipt makes of it. The
daemon takes 500 characters, and none that is only half of one. The code of all of
these is ``busy``, and that is what stands there if an effect says nothing."""


