"""A suggestion in words: what is proposed, what happened, what is left of it.

The daemon's transaction journal is the only source. If it cannot prove that
something happened, the sentence says so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import Choice, StepView, SuggestionView
from cortex.services.presentation.words import MINUTE_MS, count, number, sentence

LINGER_MS = 10_000
"""How long the last word stays on the screen when nothing is left to decide."""

Kind = Literal["open", "search", "bring", "show"]
"""What a step does: open a page, search the web, bring a tab forward, show a file."""

State = Literal["proposed", "working", "done", "undone", "yours", "failed", "unsure"]

_PROPOSED = {"open": "Open {}", "search": "Search for {}", "bring": "Go to {}", "show": "Show {}"}
_DONE = {"open": "{}", "search": "Results for {}", "bring": "{} is in front", "show": "{}"}
_UNDONE = {
    "open": "{} is closed again",
    "search": "The search is closed again",
    "bring": "You are back where you were",
    "show": "{} is back where it was",
}
_YOURS = {
    "open": "{} stays open",
    "search": "The search stays open",
    "bring": "{} stays in front",
    "show": "{} stays where you are",
}
_ONE = {"open": "Open it", "search": "Search", "bring": "Go there", "show": "Show it"}
_THINGS = {"open": "tab", "search": "tab", "bring": "tab", "show": "file"}
_HAPPENED = {
    "open": "opened", "search": "opened", "bring": "brought forward", "show": "shown",
}

_LATER = Choice(act="not_now", label="Not now")
_WHY = Choice(act="why", label="Why this?")
_CLOSE = Choice(act="close", label="Got it")


@dataclass(frozen=True, slots=True)
class Step:
    """One change, and where it stands."""

    id: str
    kind: Kind
    name: str
    """What a person would call it: "str.split in the Python docs", "parser.py, line 88"."""
    place: str
    """The site's address, or the program. Never a description somebody else made up."""
    state: State = "proposed"
    trouble: str = ""
    """Why it failed or cannot be told, as a sentence about the program."""


@dataclass(frozen=True, slots=True)
class Story:
    """Everything that is known about one suggestion."""

    id: str
    headline: str
    summary: str
    steps: Sequence[Step] = ()
    tips: Sequence[str] = ()
    """What to do by hand, when there is nothing Cortex could do itself."""
    reasons: Sequence[str] = ()
    manifest_sha256: str | None = None
    agreed: bool = False
    """The person has pressed the button."""
    taking_back: bool = False
    closed: bool = False
    """Turned down, run out, or kept for good."""
    ends: int | None = None
    """Until when it may be agreed to; after that, until when it can be undone."""
    changed_at: int = 0
    obstacle: str = ""
    """Why it cannot be done at the moment: "VS Code isn't connected."."""


def tell(story: Story, now: int, *, rev: int) -> SuggestionView:
    """Compose the card for this moment."""

    if story.closed:
        return _card(story, rev, phase="gone", title=sentence(story.headline))
    states = {step.state for step in story.steps}
    if not story.steps:
        return _advice(story, rev)
    if story.taking_back:
        return _card(story, rev, phase="undoing", title="Taking it back.", note="One moment")
    if not story.agreed:
        return _proposal(story, rev)
    if states & {"proposed", "working"}:
        return _card(
            story, rev, phase="working", title=sentence(story.headline),
            text=sentence(story.summary), note="One moment",
        )
    if "unsure" in states:
        return _uncertain(story, rev)
    if states == {"done"}:
        return _done(story, now, rev)
    if "yours" in states:
        return _left(story, rev)
    if states == {"undone"}:
        return _farewell(story, rev, "undone", "Undone.", "Everything is back as it was.")
    # Steps agreed to together are taken back together when one of them fails.
    troubles = " ".join(dict.fromkeys(sentence(s.trouble) for s in story.steps if s.trouble))
    if "undone" in states:
        troubles = f"{troubles} So the rest was taken back.".strip()
    return _farewell(story, rev, "nothing", "Nothing changed.", troubles)


# -- each phase -------------------------------------------------------------


def _advice(story: Story, rev: int) -> SuggestionView:
    return SuggestionView(
        rev=rev, id=story.id, phase="proposed",
        title=sentence(story.headline), text=sentence(story.summary),
        steps=tuple(
            StepView(id=f"tip-{index}", text=tip.rstrip("."), where="", state="proposed")
            for index, tip in enumerate(story.tips, start=1)
        ),
        asides=(_CLOSE, _WHY) if story.reasons else (_CLOSE,),
        why=tuple(sentence(reason) for reason in story.reasons),
        ends=story.ends,
    )


def _proposal(story: Story, rev: int) -> SuggestionView:
    first = story.steps[0]
    label = _ONE[first.kind] if len(story.steps) == 1 else f"Do {_together(len(story.steps))}"
    return _card(
        story, rev, phase="proposed", title=sentence(story.headline),
        text=sentence(story.summary),
        main=None if story.obstacle else Choice(act="do", label=label),
        note=sentence(story.obstacle),
        asides=(_LATER, _WHY) if story.reasons else (_LATER,),
        ends=story.ends,
    )


def _done(story: Story, now: int, rev: int) -> SuggestionView:
    left = 0 if story.ends is None else max(0, story.ends - now)
    return _card(
        story, rev, phase="done", title=f"Done. {_happened(story.steps)}",
        text="Nothing else changed.",
        main=_undo(len(story.steps)) if left else None, note=_for_how_long(left), ends=story.ends,
    )


def _left(story: Story, rev: int) -> SuggestionView:
    mine = [step for step in story.steps if step.state == "yours"]
    things = {_THINGS[step.kind] for step in mine}
    what = count(len(mine), things.pop()) if len(things) == 1 else count(len(mine), "thing")
    title = f"Undone, except {what}." if len(mine) < len(story.steps) else "Nothing was taken back."
    each = "it" if len(mine) == 1 else "them"
    now_yours = "It is yours now." if len(mine) == 1 else "They are yours now."
    return _farewell(
        story, rev, "undone", title,
        f"You have used {each} since, so Cortex left {each} alone. {now_yours}",
    )


def _uncertain(story: Story, rev: int) -> SuggestionView:
    doubtful = [step for step in story.steps if step.state == "unsure"]
    trouble = " ".join(dict.fromkeys(sentence(step.trouble) for step in doubtful if step.trouble))
    look = f"Have a look at {doubtful[0].name}."
    return _card(
        story, rev, phase="unsure", title="Cortex can’t tell if it worked.",
        text=f"{trouble} {look}".strip(),
        main=Choice(act="undo", label="Undo what it can", marked=True), asides=(_CLOSE,),
    )


def _farewell(
    story: Story, rev: int, phase: Literal["undone", "nothing"], title: str, text: str
) -> SuggestionView:
    return _card(story, rev, phase=phase, title=title, text=text, asides=(_CLOSE,),
                 ends=story.changed_at + LINGER_MS)


def _card(
    story: Story,
    rev: int,
    *,
    phase: Literal["proposed", "working", "done", "undoing", "undone", "nothing", "unsure", "gone"],
    title: str,
    text: str = "",
    main: Choice | None = None,
    note: str = "",
    asides: tuple[Choice, ...] = (),
    ends: int | None = None,
) -> SuggestionView:
    return SuggestionView(
        rev=rev, id=story.id, manifest_sha256=story.manifest_sha256,
        step_ids=tuple(step.id for step in story.steps), phase=phase, title=title, text=text,
        steps=tuple(
            StepView(id=step.id, text=_text(step), where=step.place, state=step.state)
            for step in story.steps
        ),
        main=main, note=note, asides=asides,
        why=tuple(sentence(reason) for reason in story.reasons), ends=ends,
    )


# -- words ------------------------------------------------------------------


def _text(step: Step) -> str:
    table = {"done": _DONE, "undone": _UNDONE, "yours": _YOURS}.get(step.state, _PROPOSED)
    text = table[step.kind].format(step.name)
    return text[0].upper() + text[1:] if table is _PROPOSED else text


def _happened(steps: Sequence[Step]) -> str:
    """"One tab opened, one file shown."""

    counts: dict[tuple[str, str], int] = {}
    for step in steps:
        what = _THINGS[step.kind], _HAPPENED[step.kind]
        counts[what] = counts.get(what, 0) + 1
    return sentence(", ".join(f"{count(n, thing)} {how}" for (thing, how), n in counts.items()))


def _together(steps: int) -> str:
    return "both" if steps == 2 else f"all {number(steps)}"


def _undo(steps: int) -> Choice:
    label = "Undo" if steps == 1 else f"Undo {_together(steps)}"
    return Choice(act="undo", label=label, marked=True)


def _for_how_long(milliseconds: int) -> str:
    if not milliseconds:
        return ""
    if milliseconds < MINUTE_MS:
        return "for a few more seconds"
    minutes = milliseconds // MINUTE_MS
    return "for one more minute" if minutes == 1 else f"for {minutes} more minutes"
