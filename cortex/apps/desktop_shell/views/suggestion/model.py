"""How it stands with the card: the latest document, and what the person has done about it.

There is no clock in here. Whoever asks says what time it is, in Unix milliseconds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType
from typing import Final, Literal

from cortex.libs.schemas.views import Choice, StepView, SuggestionAct, SuggestionView

Act = Literal["do", "undo", "ask", "not_now", "why", "close", "breathe"]

JUST_NOW_MS: Final = 400
"""So long a button that has just come cannot be pressed. The click was meant for the window
behind the card, and the key for the button that stood here before."""
PATIENCE_MS: Final = 60_000
"""So long a card whose time is over waits for somebody who is still on it."""
_LONGEST_MS: Final = 60_000
"""A timer stands still while the Mac sleeps, so it is never set for longer than this."""
_HELD_MS: Final = 500

TOO_LATE: Final[Mapping[Act, str]] = MappingProxyType({
    "do": "It is over.", "undo": "Too late to undo.",
})
"""What stands where a button was, once nobody can press it any more."""
NO_ANSWER: Final = "Cortex didn’t answer."
"""These the card knows better than the latest document."""

SPOKEN: Final[Mapping[str, str]] = MappingProxyType({"working": "in progress", "done": "done"})
"""How a step stands, for those who listen, where only the ring shows it. Whatever else became of
one, its own words say."""
WHERE_IT_IS: Final = "It is under Show the suggestion, in the menu of Cortex."
"""A card never takes the keyboard by itself, so whoever listens has to know the way to it."""
_CHANGES: Final = frozenset({"do", "undo"})
ASKS: Final = _CHANGES | {"ask"}
"""What is pressed here has to be done elsewhere, and the next document says what came of it."""
AT_WORK: Final = ("working", "undoing")
"""The phases in which it is being done."""


@dataclass(frozen=True, slots=True)
class Line:
    """The last line of the card: what can be pressed now, and the note beside it."""

    main: Choice | None = None
    note: str = ""
    asides: tuple[Choice, ...] = ()
    waits: bool = False
    """For the answer to the last press. Until it is there, ``main`` cannot be pressed."""
    over: bool = False
    """There is nothing left to decide, and somebody is still on the card."""
    trouble: str = ""
    """What became of the last press, if nothing did. It stands under the line."""


class Standing:
    """Every document is newer than the one before, whatever it is about."""

    def __init__(self) -> None:
        self.view: SuggestionView | None = None
        self.answer: Literal["", "awaited", "missing"] = ""
        """That to one of ``ASKS``, if it was pressed on this very document."""
        self._agreed = False
        """What was pressed changes something."""
        self._elsewhere = ""
        """The one that somebody has gone to a window of its own for."""
        self._rev = -1
        self._gone = False
        self._ends: int | None = None
        self._since = 0
        self._away: tuple[str, set[str]] = "", set()
        """Which one the person wants to see no more of, and in which phases."""

    # -- what happens ------------------------------------------------------

    def hear(self, view: SuggestionView, now: int) -> bool:
        """Take in a document. Says whether it was news."""

        if view.rev <= self._rev:
            return False
        self._rev = view.rev
        before, gone = self.view, view.phase == "gone"
        another = before is None or before.id != view.id
        if gone and another:
            return False
        asked, self.answer = bool(self.answer), ""
        if gone:
            self._ends = now if self._ends is None else min(self._ends, now)
            self._gone = True
            if asked:
                self.put_away()
            return True
        if before is None or another or _buttons(before) != _buttons(view):
            self._since = now
        self.view, self._ends, self._gone = view, view.ends, False
        return True

    def arrive(self, now: int) -> None:
        """The card comes by itself, perhaps under somebody's pointer."""

        self._since = now

    def press(self, act: Act) -> SuggestionAct | None:
        """What to report, if anything. A way out needs no answer: the card goes at once.

        Whoever turns away from what they have just agreed to has not turned it down. It is
        on its way, and "Not now" would only take away the card that has the Undo for it. So
        nobody is told, and what comes of it brings the card back.
        """

        if self.view is None:
            raise ValueError("there is nothing to press")
        if act in ASKS:
            self.answer, self._agreed = "awaited", act in _CHANGES
        else:
            self.put_away()
            if self.answer and self._agreed:
                return None
        return _report(self.view, act)

    def nobody_answers(self) -> None:
        """The press was lost, and can be made again."""

        if self.answer:
            self.answer = "missing"

    def put_away(self) -> None:
        """The person wants to see no more of it. It comes back when it has something else to
        say, or when it is asked for. To somebody who has just agreed to it, that it is being
        done is nothing else."""

        if self.view is not None:
            at_work = AT_WORK if self.answer and self._agreed else ()
            self._away = self.view.id, {self.view.phase, *at_work}

    def step_aside(self, name: str) -> None:
        """Somebody reads in another window what is about this one, and it would lie over that.
        Without a name they do not any more."""

        self._elsewhere = name

    def ask_for(self) -> None:
        """The person wants to see it after all."""

        self._away, self._elsewhere = ("", set()), ""

    # -- questions ---------------------------------------------------------

    def over(self, now: int) -> bool:
        """There is nothing left to decide."""

        return self._gone or (self._ends is not None and now >= self._ends)

    def can_be_asked_for(self, now: int) -> bool:
        """There is something to show, also if it was put away."""

        return self.view is not None and (not self.over(now) or self.answer == "awaited")

    def there(self, now: int, *, held: bool = False) -> bool:
        """Whether the card is to be seen.

        ``held``: somebody is on it, with the pointer or with the keyboard. It does not go
        from under them: the press that is on its way would land in the window behind it.
        """

        name, phases = self._away
        if self.view is None or self.view.id == self._elsewhere:
            return False
        if self.view.id == name and self.view.phase in phases:
            return False
        if self.can_be_asked_for(now):
            return True
        return held and self._ends is not None and now < self._ends + PATIENCE_MS

    def look_again(self, now: int) -> int | None:
        """In how many milliseconds that may be another answer, if nothing happens till then."""

        if self._ends is None:
            return None
        return _HELD_MS if self.over(now) else min(self._ends - now, _LONGEST_MS)

    def line(self, now: int) -> Line:
        """A button that nobody can press any more is not there, and a word is in its place."""

        view, waits = self.view, self.answer == "awaited"
        if view is None:
            return Line()
        main, note, over = view.main, view.note, self.over(now) and not waits
        if over and main is not None:
            note = TOO_LATE.get(main.act, note)
            main = None
        return Line(main, note, view.asides, waits, over, NO_ANSWER if self.answer == "missing" else "")

    def may_press(self, act: Act, now: int) -> bool:
        if 0 <= now - self._since < JUST_NOW_MS:
            return False
        return act not in ASKS or not (self.answer == "awaited" or self.over(now))


def way_out(view: SuggestionView | None) -> Act | None:
    """The choice that Escape stands for, if there is one.

    None once it is done. For some minutes that can be undone, and Escape is a quick word: it
    must not be the one that lets go of it. The card goes, and comes back when it is asked for.
    """

    asides = view.asides if view and view.phase != "done" else ()
    return next((choice.act for choice in asides if choice.act in ("not_now", "close")), None)


Seen = tuple[SuggestionView, Line]


def news(before: Seen | None, now: Seen) -> str:
    """What those who listen have not heard yet. That the minutes run is none."""

    view, line = now
    words = " ".join(part for part in (view.title, view.text, "" if line.main else line.note) if part)
    if before is None or before[0].id != view.id:
        return _offer(view, line) if view.phase == "proposed" else words
    was, stood = before
    if (was.title, was.text) != (view.title, view.text):
        return words
    trouble = line.trouble if line.trouble != stood.trouble else ""
    another = (was.phase, stood.main) != (view.phase, line.main)
    note = line.note if another and line.note != stood.note else ""
    return f"{trouble} {note}".strip()


def _offer(view: SuggestionView, line: Line) -> str:
    """Why Cortex speaks, everything that it would do, each with its place, and how one gets there
    without a mouse. Nobody agrees to what they have not heard."""

    what = f"Cortex can {told(view.steps)}." if line.main and view.steps else view.text
    return " ".join(part for part in (view.title, what, "" if line.main else line.note, WHERE_IT_IS) if part)


def told(steps: Sequence[StepView]) -> str:
    """"open re.match in the Python docs, docs.python.org, and show parser.py, line 88, VS Code"."""

    each = [", ".join(part for part in (f"{step.text[:1].lower()}{step.text[1:]}", step.where) if part) for step in steps]
    return ", and ".join([", ".join(each[:-1]), each[-1]] if each[1:] else each)


def _buttons(view: SuggestionView) -> tuple[tuple[str, str], ...]:
    main = (view.main,) if view.main else ()
    return tuple((choice.act, choice.label) for choice in (*main, *view.asides))


def _report(view: SuggestionView, act: Act) -> SuggestionAct:
    """What was on the screen is what the person agrees to. The same button on the same
    document is the same press, however often it is made."""

    name = "\n".join(("desktop", view.id, str(view.rev), act))
    return SuggestionAct(
        id=view.id, act=act, manifest_sha256=view.manifest_sha256, step_ids=view.step_ids,
        request_id=sha256(name.encode()).hexdigest()[:32],
    )
