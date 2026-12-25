"""A suggestion in words: what is proposed, what happened, what is left of it.

The daemon's transaction journal is the only source. If it cannot prove that
something happened, the sentence says so.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import Choice, StepView, SuggestionView
from cortex.services.presentation.words import Calendar, count, number, sentence

LINGER_MS = 10_000
"""How long the last word stays on the screen when nothing is left to decide."""
WAITS_MS = 5_000
"""After this long, whoever sees that something is being done need not wait for it any longer."""

Kind = Literal["open", "search", "bring", "show"]
"""What a step does: open a page, search the web, bring a tab forward, show a file."""

State = Literal["proposed", "working", "done", "already", "undone", "yours", "failed", "unsure"]
"""Where a step stands. ``already``: it was so before, and nothing had to be done."""

_PROPOSED = {"open": "Open {}", "search": "Search for {}", "bring": "Go to {}", "show": "Show {}"}
_THERE = {"open": "{}", "search": "Results for {}", "bring": "{}", "show": "{}"}
"""What a step says it does, and what it is called once it is no plan any more."""
_BECAME: Mapping[State, Mapping[Kind, str]] = {
    "undone": {
        "open": "closed again", "search": "closed again",
        "bring": "back as it was", "show": "back as it was",
    },
    "yours": {
        "open": "stays open", "search": "stays open",
        "bring": "stays in front", "show": "stays in front",
    },
    "already": {
        "open": "open already", "search": "open already",
        "bring": "in front already", "show": "in front already",
    },
    "failed": dict.fromkeys(("open", "search", "bring", "show"), "didn’t work"),
    "unsure": dict.fromkeys(("open", "search", "bring", "show"), "uncertain"),
}
"""What became of it stands where its place was."""
_ONE = {"open": "Open it", "search": "Search", "bring": "Go there", "show": "Show it"}
THINGS = {"open": "tab", "search": "tab", "bring": "tab", "show": "file"}
"""What each kind of step puts on the screen."""
_HAPPENED = {
    "open": "opened", "search": "opened", "bring": "brought forward", "show": "shown",
}

_FULL = "Cortex can’t write it down. Look whether the disk is full."
_LATER = Choice(act="not_now", label="Not now")
_ASK = Choice(act="ask", label="Ask Claude")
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
    """Why it failed, or cannot be told; why it stayed, if it was to be taken back.
    A sentence about the program or the person, never the text of an error."""


@dataclass(frozen=True, slots=True)
class Story:
    """Everything that is known about one suggestion."""

    id: str
    headline: str
    summary: str
    steps: Sequence[Step]
    """At least one. Cortex says nothing if there is nothing it could do."""
    reasons: Sequence[str] = ()
    manifest_sha256: str | None = None
    agreed: bool = False
    """The person has pressed the button."""
    taking_back: bool = False
    gave_up: bool = False
    """It is or was taken back because it did not come to its end. Nobody asked for that."""
    because: str = ""
    """Why Cortex began to take it back by itself, if it did and it is not for a step to say:
    "Cortex was closed before it was done"."""
    stuck: bool = False
    """Taking it back was tried, and something is still there."""
    closed: bool = False
    """Turned down, run out, or kept for good."""
    ends: int | None = None
    """Until when it may be agreed to; after that, until when it can be undone."""
    changed_at: int = 0
    obstacle: str = ""
    """Why it cannot be done, or taken back, at the moment: "VS Code isn't connected."."""
    may_ask: bool = False
    """Claude can be asked for something better. That press shows what Claude would get, and sends
    nothing."""
    unwritten: bool = False
    """Nothing came of the last press, for it could not be written down."""


def tell(story: Story, now: int, calendar: Calendar, *, rev: int) -> SuggestionView:
    """Compose the card for this moment."""

    view = _tell(story, now, calendar, rev=rev)
    if not story.unwritten or view.main is None:
        return view
    what = "done" if view.main.act == "do" else "taken back"
    return view.model_copy(update={"text": f"Nothing was {what}, because {_FULL}"})


def nothing_opened(name: str, now: int, *, rev: int) -> SuggestionView:
    """What somebody wanted to go on with, if that could not be written down."""

    return SuggestionView(
        rev=rev, id=name, phase="nothing", title="Nothing was opened.", text=_FULL,
        asides=(_CLOSE,), ends=now + LINGER_MS,
    )  # fmt: skip


def _tell(story: Story, now: int, calendar: Calendar, *, rev: int) -> SuggestionView:
    if story.closed:
        return _card(story, rev, phase="gone", title=sentence(story.headline))
    states = {step.state for step in story.steps}
    if story.taking_back:
        return _undoing(story, rev)
    if not story.agreed:
        return _proposal(story, rev)
    if states & {"proposed", "working"}:
        return _card(
            story, rev, phase="working", title=sentence(story.headline),
            text=sentence(story.summary), note="One moment",
            asides=(_CLOSE,) if abs(now - story.changed_at) >= WAITS_MS else (),
        )
    if "unsure" in states:
        return _uncertain(story, rev)
    if "done" in states:
        return _stuck(story, rev) if story.stuck else _done(story, now, calendar, rev)
    if "yours" in states:
        return _left(story, rev)
    if states == {"already"}:
        it = "It was" if len(story.steps) == 1 else "It was all"
        return _farewell(story, rev, "nothing", f"{it} there already.", "")
    if "undone" in states and not story.gave_up:
        text = f"{sentence(story.because)} Everything is back as it was.".strip()
        return _farewell(story, rev, "undone", "Undone.", text)
    return _nothing(story, rev)


def in_the_end(view: SuggestionView) -> str:
    """What is left to say about it on the page of that day: "One tab opened." What was meant for
    somebody who might still press something is not."""

    if view.phase == "nothing":
        return f"{view.title} {view.text}".strip()
    return view.title.removeprefix("Done. ")


# -- each phase -------------------------------------------------------------


def _proposal(story: Story, rev: int) -> SuggestionView:
    first = story.steps[0]
    label = _ONE[first.kind] if len(story.steps) == 1 else f"Do {_together(len(story.steps))}"
    return _card(
        story, rev, phase="proposed", title=sentence(story.headline),
        text=sentence(story.summary),
        main=None if story.obstacle else Choice(act="do", label=label),
        note=sentence(story.obstacle),
        asides=(_LATER, *([_ASK] if story.may_ask else []), *([_WHY] if story.reasons else [])),
        ends=story.ends,
    )


def _done(story: Story, now: int, calendar: Calendar, rev: int) -> SuggestionView:
    until = story.ends if story.ends is not None and story.ends > now else None
    there = [step for step in story.steps if step.state == "done"]
    return _card(
        story, rev, phase="done", title=f"Done. {_happened(there)}", text="Nothing else changed.",
        main=None if until is None else _undo(len(there)),
        note="" if until is None else f"until {calendar.clock(until)}",
        asides=(_CLOSE,), ends=story.ends,
    )


def _undoing(story: Story, rev: int) -> SuggestionView:
    """It goes on without the card, so the card can be put away. Whoever has to take it
    back may be away for days."""

    waits = sentence(story.obstacle)
    text = " ".join(part for part in (_ended(story), _why(story, "done"), waits) if part)
    return _card(
        story, rev, phase="undoing", title="Taking it back.", text=text or "One moment.",
        asides=(_CLOSE,),
    )


def _stuck(story: Story, rev: int) -> SuggestionView:
    """If nobody is there who could try again, there is no button for it."""

    some = any(step.state in ("undone", "yours") for step in story.steps)
    return _card(
        story, rev, phase="unsure",
        title="Not everything could be taken back." if some else "It could not be taken back.",
        text=f"{_ended(story)} {_why(story, 'done')}".strip(),
        main=None if story.obstacle else Choice(act="undo", label="Try again", marked=True),
        asides=(_CLOSE,),
    )


def _left(story: Story, rev: int) -> SuggestionView:
    mine = [step for step in story.steps if step.state == "yours"]
    things = {THINGS[step.kind] for step in mine}
    what = count(len(mine), things.pop()) if len(things) == 1 else count(len(mine), "thing")
    states, ended = {step.state for step in story.steps}, _ended(story)
    title = f"Undone, except {what}." if "undone" in states else "Nothing was taken back."
    if story.gave_up and "failed" in states:
        title = "Not all of it worked."
    since, stay = _since(mine), "it stays" if len(mine) == 1 else "they stay"
    text = f"{since[0].upper()}{since[1:]}, so {stay}."
    if ended:
        them = f"The {THINGS[mine[0].kind]} stays" if len(mine) == 1 else f"{_together(len(mine))} stay"
        text = f"{ended} {sentence(f'{them}, because {since}')}"
    return _farewell(story, rev, "undone", title, text)


def _since(mine: Sequence[Step]) -> str:
    """Why these are left alone: "you have used it since". Whoever has left one says why, and
    speaks of that one."""

    if len(mine) > 1 or not mine[0].trouble:
        return f"you have used {'them' if len(mine) > 1 else 'it'} since"
    why = mine[0].trouble.split(", so ")[0].rstrip(".").replace("this tab", "it")
    return why[0].lower() + why[1:]


def _nothing(story: Story, rev: int) -> SuggestionView:
    """Steps agreed to together are taken back together when one of them fails."""

    why, states = _why(story, "failed", whole=story.because), {step.state for step in story.steps}
    if "undone" in states:
        what = "the rest" if "failed" in states else "it"
        text = f"{(why or 'Not all of it worked').rstrip('.')}, so {what} was taken back."
    else:
        text = why or "Cortex doesn’t know why."
    return _farewell(story, rev, "nothing", "Nothing changed.", text)


def _uncertain(story: Story, rev: int) -> SuggestionView:
    """The undo is for all that may be there, whether anybody can tell or not."""

    doubtful = next(step for step in story.steps if step.state == "unsure")
    return _card(
        story, rev, phase="unsure", title="Cortex can’t tell if it worked.",
        text=f"{_why(story, 'unsure')} Have a look at {doubtful.name}.".strip(),
        main=None if story.obstacle else Choice(act="undo", label="Undo", marked=True),
        asides=(_CLOSE,),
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
            StepView(
                id=step.id, text=_text(step),
                where=_BECAME[step.state][step.kind] if step.state in _BECAME else step.place,
                state="done" if step.state == "already" else step.state,
            )
            for step in story.steps
        ),
        main=main, note=note, asides=asides,
        why=tuple(sentence(reason) for reason in story.reasons), ends=ends,
    )


# -- words ------------------------------------------------------------------


def _text(step: Step) -> str:
    """What it does, as long as it has not been done, and what it is from then on."""

    plan = step.state in ("proposed", "working")
    text = (_PROPOSED if plan else _THERE)[step.kind].format(step.name)
    # A name is written as it is, also at the beginning. An article is not a name.
    return text[0].upper() + text[1:] if text.startswith(("the ", "a ", "an ", "your ")) else text


def _why(story: Story, *states: State, whole: str = "") -> str:
    """What is known about the steps that stand like this, and about the ``whole``. Each
    reason is said once."""

    reasons = [step.trouble for step in story.steps if step.state in states]
    return " ".join(dict.fromkeys(sentence(reason) for reason in [*reasons, whole] if reason))


def _ended(story: Story) -> str:
    """Why it is taken back, if nobody asked for that."""

    steps: tuple[State, ...] = ("failed", "unsure") if story.gave_up else ()
    return _why(story, *steps, whole=story.because)


def _happened(steps: Sequence[Step]) -> str:
    """"One tab opened, one file shown."""

    counts: dict[tuple[str, str], int] = {}
    for step in steps:
        what = THINGS[step.kind], _HAPPENED[step.kind]
        counts[what] = counts.get(what, 0) + 1
    return sentence(", ".join(f"{count(n, thing)} {how}" for (thing, how), n in counts.items()))


def _together(steps: int) -> str:
    return "both" if steps == 2 else f"all {number(steps)}"


def _undo(steps: int) -> Choice:
    label = "Undo" if steps == 1 else f"Undo {_together(steps)}"
    return Choice(act="undo", label=label, marked=True)
