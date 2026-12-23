"""An undo that overtakes the change it is about.

The far end is ``countermand``'s own participant. In the picture of the mistake
it is one that answers from what it can see, and remembers nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.journal import Change, Journal, Kept, Place
from countermand.participant import (
    Absent,
    Do,
    Gone,
    Made,
    Moment,
    Participant,
    Ready,
    Refused,
    Report,
    Standing,
    Step,
    Undo,
    Undone,
)

from cortex.scripts.pictures.drawing import Letter, Picture, Stretches, Word, by_day_and_night

STEP = Step("page", "grant", "digest", ends=1_000_000, act="page")
END = 100.0


@dataclass
class Browser:
    """A browser with one page that may be open, and a durable note book."""

    say: Callable[[str], None]
    open: bool = False
    kept: Kept = field(default_factory=Kept)

    def keep(self, change: Change) -> None:
        self.kept = self.kept.after(change)

    # -- what the participant does to the browser

    def prepare(self, act: Any) -> Ready:
        return Ready({"page": act})

    def make(self, act: Any, inverse: Mapping[str, Any], amend: Any) -> Made:
        self.open = True
        return Made("open", act)

    def find(self, inverse: Mapping[str, Any]) -> Standing | Absent:
        return Standing(inverse) if self.open else Absent()

    def undo(self, inverse: Mapping[str, Any], asked: bool) -> Undone | Gone:
        was_open, self.open = self.open, False
        return Undone("closed", None) if was_open else Gone("nothing there", None)

    # -- what it needs around it

    def clock(self) -> Moment:
        return Moment(0, 0)

    def gate(self, command: Do) -> Refused | None:
        return None

    def word(self, report: Report) -> str:
        return type(report.outcome).__name__

    def send(self, body: Any) -> None:
        self.say(str(body))

    def trouble(self, error: Exception) -> None:
        raise error


class Forgetful:
    """The mistake: whoever finds nothing to undo says so, and leaves it at that."""

    def __init__(self, browser: Browser) -> None:
        self.browser = browser

    def do(self, command: Do) -> None:
        self.browser.make(command.steps[0].act, {}, None)
        self.browser.say("Made")

    def undo(self, command: Undo) -> None:
        self.browser.say(type(self.browser.undo({}, True)).__name__)


def overtaken(mistake: bool) -> Picture:
    """The change is held up on its way, and its undo is not."""

    end = (
        "It opens the page. Everybody believes that this was undone, and the page stands there."
        if mistake
        else "The browser remembers that it was taken back, and does not open the page."
    )
    picture = Picture(
        "An undo arrives before the change it is about.",
        "An agent asks a browser to open a page. The request is held up. The agent asks to undo it."
        " That arrives first, and the answer is that nothing is left to undo. Then the request"
        f" arrives. {end}",
        {"agent": "agent", "browser": "browser"},
        frozenset(),
    )
    now = 0.0

    def answer(said: str) -> None:
        picture.letters.append(Letter("browser", "agent", now, now + 3))

    browser = Browser(answer)
    far: Any = Forgetful(browser)
    if not mistake:
        far = Participant(Journal(browser.kept, keep=browser.keep), browser, browser)
        far.connected("agent")
    page = picture.strokes["browser"] = Stretches()
    letters: list[tuple[float, float, Callable[[], None]]] = [
        (18, 62, lambda: far.do(Do(Place("agent", 18), 1, LET_GO_AFTER_MS, (STEP,)))),
        (34, 37, lambda: far.undo(Undo("undo", "asked", True, 34, Place("agent", 34), (STEP,)))),
    ]
    for sent, arrives, read in sorted(letters, key=lambda letter: letter[1]):
        page.look(arrives, browser.open)
        now = arrives
        picture.letters.append(Letter("agent", "browser", sent, arrives))
        read()
        page.look(arrives, browser.open)
    page.look(END, browser.open)
    picture.length = END
    picture.words += [
        Word("agent", 18, "open the page", middle=True), Word("agent", 34, "undo"),
        Word("agent", 40, "\u201cnothing is left of it\u201d"),
        Word("browser", 63 if mistake else 62, "opens the page" if mistake else "will not open it"),
    ]
    if not mistake:
        picture.words.append(Word("browser", 37, "remembers that"))
    if browser.open:
        picture.highlight = (62, END, "")
    return picture


def pictures() -> dict[str, str]:
    return {
        **by_day_and_night("undo-mistake", overtaken(True)),
        **by_day_and_night("undo", overtaken(False)),
    }
