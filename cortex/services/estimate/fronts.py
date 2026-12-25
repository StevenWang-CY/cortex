"""What was in front, what it belonged to, and when somebody was there.

Whoever writes code goes from the editor to its terminal and on to the page that explains an
error, and is with one thing all the while. So whatever is in front has a role, and what
only helps belongs to the work it was opened from.

=========  =================================  ==============================================
Role       What                               Counts to
=========  =================================  ==============================================
``work``   an editor with its repository, a   itself
           document, a site, any program
           that nobody knows
``tool``   a terminal, a page on localhost,   the work in front before it, for however long
           a simulator, a database client
``help``   documentation, a search, an        the same, for up to ten minutes in one go.
           assistant, a PDF, the Finder       Beyond that all of them are one thing
``aside``  mail, chat, news, video, music     itself
``away``   no screen at all, as the camera    itself, and nobody can tell what it is
           sees it: a phone, paper, somebody
=========  =================================  ==============================================

Other work takes the place of the work before it once it was in front for more than a minute
of the last five. Until then it was a look, and the terminal stays where it belonged.

After a break there was no work yet. Until it comes, the first tool or helping page stands
in its place, and then it was the work's all along.

Times are in seconds, on a clock that is never set and goes on while the Mac sleeps.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from math import inf
from typing import Literal, NamedTuple

Role = Literal["work", "tool", "help", "aside", "away"]

PASSING = 2.0
"""Whatever is in front for less counts to what was there before it."""
LOOK = 60.0
"""Whatever is elsewhere for no longer is a look. It ends nothing and takes nothing over."""
HELPS = 10 * 60.0
STILL = {False: 2 * 60.0, True: 5 * 60.0}
"""After so long without a touch nobody knows whether somebody is still there. The second is for
where something is read or watched."""
ABSENCE = 5 * 60.0
"""That is a break. The line of the day has a gap there, see ``BREAK_MS`` in
:mod:`cortex.services.presentation.line`."""
MANY = 100
"""Nobody brings so many things to the front without a touch."""


class InFront(NamedTuple):
    """What is in front."""

    thing: str = ""
    """Is only ever compared. Empty: nobody can tell what it is."""
    role: Role = "aside"
    reading: bool = False
    """It is there to be read or watched."""


@dataclass(frozen=True, slots=True)
class Front:
    """Something was in front, and these are the parts of that time that are known."""

    thing: str
    role: Role
    known: tuple[tuple[float, float], ...]

    @property
    def lasted(self) -> float:
        """From the first moment that is known to the last."""

        return self.known[-1][1] - self.known[0][0]


@dataclass(frozen=True, slots=True)
class Span:
    """Somebody was there, and with this thing."""

    start: float
    end: float
    thing: str
    aside: bool = False
    away: bool = False
    """They looked at no screen. What they were with then has no name."""

    @property
    def seconds(self) -> float:
        return self.end - self.start


class Whose(NamedTuple):
    """What a front counts to, and whether that is an aside or no screen at all."""

    thing: str
    aside: bool = False
    away: bool = False


@dataclass(frozen=True, slots=True)
class Home:
    """What tools and helping pages belong to at one moment."""

    thing: str = ""
    """Empty if there was nothing yet that they could belong to."""
    is_work: bool = False
    """If not, something else stands in its place."""
    last: Whose | None = None
    """What the front before this one counted to."""
    go: str = ""
    """The helping page with which they went away from there."""
    helped: float = 0.0
    """How long helping pages were in front since then."""

    def take(self, front: Front, lately: Iterable[float]) -> tuple[Whose, Home]:
        """What this front counts to, having lasted for so long, and what is home after it.

        ``lately`` tells how much of the last five minutes its thing had had, at the end of
        each part of the front that is known.
        """

        thing, last = front.thing, self.last
        if front.lasted < PASSING and last is not None and last.thing != thing:
            return last, self
        if front.role == "work" and (
            not self.is_work or thing == self.thing or max(lately) > LOOK
        ):
            return Whose(thing), Home(thing, True, Whose(thing))
        if front.role in ("work", "aside", "away"):
            # No way back to the work either: whoever reads on after it goes on reading.
            whose = Whose(thing, front.role == "aside", front.role == "away")
            return whose, replace(self, last=whose)
        whose = Whose(self.thing or thing)
        if front.role == "tool":
            return whose, Home(whose.thing, self.is_work, whose)
        go, helped = self.go or thing, self.helped + front.lasted
        if helped <= HELPS:
            return whose, Home(whose.thing, self.is_work, whose, go, helped)
        # So much is no help any more, and it was none for a work that comes only now.
        home = self.thing if self.is_work else ""
        return Whose(go), Home(home, self.is_work, Whose(go), go, helped)

    def is_sure_of(self, front: Front) -> bool:
        """Whether nothing can change any more what this counts to, however long it lasts."""

        if front.role == "help":
            return self.helped + front.lasted > HELPS
        return front.lasted >= PASSING


class Watch:
    """What is in front, and when somebody was there.

    A touch vouches for somebody for two minutes, or for five where something is read or
    watched. If the next one comes within that time, they were there all the while.
    Otherwise nothing is known from the first of them on.

    That something else is in front is no touch: programs also come to the front by
    themselves. What is left of the time then goes on in the measure of what came: half of
    the two minutes is half of the five.
    """

    def __init__(self, shown: InFront = InFront(), last: float | None = None) -> None:
        self.last = last
        """When somebody was last known to be there, if anybody was."""
        self._fronts = [(shown, last or 0.0)]
        """What was in front since the last touch, and since when. The last is there now."""
        self._known: tuple[tuple[float, float], ...] = ()
        """Of the first of them: what is known of the time before that."""
        self._vouched = -inf
        """Until when the last touch vouches for somebody."""

    @property
    def shown(self) -> InFront:
        return self._fronts[-1][0]

    def there(self, at: float) -> bool:
        return at < self._vouched

    def left(self, at: float) -> bool:
        """Whether whoever was there has been away for as long as a break."""

        return self.last is not None and at - self.last >= ABSENCE

    def until(self, at: float) -> list[Front]:
        """What was in front, one after the other, as far as it is known at this moment."""

        ends = [] if self.last is None else [self.last]
        if self.there(at):
            ends = [*(came for _, came in self._fronts[1:]), at]
        fronts, known = [], self._known
        for (shown, begin), end in zip(self._fronts, ends, strict=False):
            if begin < min(end, at):
                known = (*known, (begin, min(end, at)))
            if known:
                fronts.append(Front(shown.thing, shown.role, known))
            known = ()
        return fronts

    # What is told returns what is over by that: what was in front, and will never be known
    # any better.

    def turn(self, at: float, shown: InFront) -> list[Front]:
        """Something else is in front from now on."""

        if self.there(at) and len(self._fronts) < MANY:
            left, before = self._vouched - at, STILL[self.shown.reading]
            self._vouched = at + left * STILL[shown.reading] / before
            self._fronts.append((shown, at))
            return []
        over = [*self.gone(), *self.until(inf)]
        self._fronts, self._known = [(shown, self.last or 0.0)], ()
        return over

    def here(self, at: float) -> list[Front]:
        """Somebody touched this Mac."""

        over: list[Front] = []
        shown, came = self._fronts[-1]
        if at >= self._vouched:
            over = self.gone()
            self._fronts = [(shown, at)]
        elif self._fronts[1:]:
            over = self.until(came)
            self._fronts, self._known = [(shown, came)], ()
        self.last, self._vouched = at, at + STILL[shown.reading]
        return over

    def gone(self) -> list[Front]:
        """From the last touch on nobody can tell, until the next one."""

        self._vouched = -inf
        known, is_over = self.until(inf), len(self._fronts) > 1
        self._fronts = [(self.shown, self.last or 0.0)]
        self._known = () if is_over or not known else known[0].known
        return known if is_over else []

    def cut(self, home: Home) -> list[Front]:
        """What was in front at the last touch, until then, if nothing can change any more
        what that counts to. What follows is a front of its own, so that nobody has to carry
        along all of a long one."""

        known = [] if self.last is None else self.until(self.last)
        if self.last is None or not known or not home.is_sure_of(known[0]):
            return []
        self._fronts[0], self._known = (self._fronts[0][0], self.last), ()
        return known
