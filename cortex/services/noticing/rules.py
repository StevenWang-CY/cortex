"""What is worth saying.

A rule sees every look, one after the other. Time counts for something only if it
was there at both ends of that time, so what a card says about minutes is never
more than what was seen. What a rule offers is one step: a page, a search, a tab
or a file. If there is no such step, it is silent.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol, runtime_checkable

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.noticing.look import Fault, File, Going, Look, Page
from cortex.services.noticing.pages import page_about_error, page_about_topic, search_for
from cortex.services.presentation.words import ago, count, duration, listed

MINUTE = 60.0
HOUR = 60 * MINUTE

AWAY = frozenset({"video", "social", "entertainment", "distraction"})
"""Kinds of pages that few people set out for when they name a goal."""

Name = Literal["same error", "hard problem", "adrift", "scattered"]


@dataclass(frozen=True, slots=True)
class Noticed:
    rule: Name
    about: str
    """What exactly. Nothing is said twice about the same thing."""
    headline: str
    summary: str
    step: SuggestedAction
    reasons: tuple[str, ...]
    """The facts it goes by, which anybody could check on the screen."""
    why_now: tuple[str, ...] = ()
    """What has moved the moment, if that was something about the person. Only the card on this Mac
    says it: it is told to nobody who is asked for a better plan."""


SOONER = "It is said sooner than usual, because you said that it is hard going."


class Rule(Protocol):
    name: ClassVar[Name]

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        """What is true now and worth saying, the most important first.

        ``passed`` is the time since the last look, or nothing if that is too long
        ago for anybody to say what went on.
        """


@dataclass(frozen=True, slots=True)
class HardGoing:
    """Something that is getting nowhere, whether or not there is a step to offer."""

    about: str
    since: float
    """When it began, on the clock of the looks."""
    minutes: int = 0
    """Of work beside the same error."""
    failed: int = 0
    """Attempts at the same problem."""


@runtime_checkable
class Watching(Protocol):
    """A rule that also knows what is hard going at the moment. It is asked for that also if nothing
    is to be said about it."""

    hard: Sequence[HardGoing]


# -- an error that will not go away -----------------------------------------


@dataclass(slots=True)
class _Struggle:
    """With one kind of error in one file."""

    appeared: float
    old: bool
    """It was there when they opened the file. They may well know about it."""
    seen: float
    worked: float = 0.0
    """Seconds of work with it in sight."""
    returned: int = 0


class SameError:
    """An error that appeared while somebody was working, and is still there.

    Errors come and go while a line is being written. Only one that stays in sight
    of somebody who goes on working is one they are stuck on. A file full of errors
    is broken in some other way, and says nothing about any one of them.

    Half of all errors are gone within a few minutes. Whoever has said that it is hard
    going, or has seen the same error come back twice, is told sooner. Whoever has been
    with one thing for long may be writing past it, and is left alone for longer. But if
    something they ran has failed since, they have run into it.
    """

    name: ClassVar[Name] = "same error"
    WAIT = 8 * MINUTE
    SOON = 5 * MINUTE
    LATE = 20 * MINUTE
    OFTEN = 2
    GONE = MINUTE
    """Away for this long, it was got rid of, and has come back if it is seen again."""
    FORGET = 30 * MINUTE
    MOST = 5

    def __init__(self) -> None:
        self._files: dict[str, tuple[float, dict[str, _Struggle]]] = {}
        self.hard: Sequence[HardGoing] = ()

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        self.hard = ()
        file = look.file
        if file is None or look.front != "editor":
            return ()
        # Of several of one kind, the one next to what they look at counts.
        by_distance = sorted(file.faults, key=lambda fault: -abs(fault.line - file.line))
        faults = {_kind(fault): fault for fault in by_distance}
        struggles = self._follow(file, faults, look, passed)
        if not look.working or len(file.faults) > self.MOST:
            return ()
        stuck = [kind for kind in faults if not struggles[kind].old]
        stuck.sort(key=lambda kind: -struggles[kind].worked)
        self.hard = [
            HardGoing(f"{file.path}\n{kind}", struggle.appeared, minutes=int(struggle.worked // MINUTE))
            for kind in stuck
            if (struggle := struggles[kind]).worked >= self.WAIT
        ]
        return [
            self._tell(file, faults[kind], kind, struggles[kind], look, step)
            for kind in stuck
            if struggles[kind].worked >= self._wait(struggles[kind], look.going)
            and (step := _explain(faults[kind])) is not None
        ]

    def _wait(self, struggle: _Struggle, going: Going) -> float:
        if going.hard or struggle.returned >= self.OFTEN:
            return self.SOON
        ran_into_it = going.failed is not None and going.failed >= struggle.appeared
        return self.LATE if going.deep and not ran_into_it else self.WAIT

    def _follow(
        self, file: File, faults: Mapping[str, Fault], look: Look, passed: float
    ) -> Mapping[str, _Struggle]:
        self._files = {
            path: (seen, struggles)
            for path, (seen, struggles) in self._files.items()
            if look.at - seen < self.FORGET
        }
        before = self._files.get(file.path)
        struggles = {} if before is None else {
            kind: struggle for kind, struggle in before[1].items()
            if look.at - struggle.seen < self.FORGET
        }
        for kind, fault in faults.items():
            struggle = struggles.setdefault(kind, _Struggle(look.at, before is None, look.at))
            absent = look.at - struggle.seen
            struggle.returned += absent > self.GONE
            if 0 < absent <= passed and look.working and file.first <= fault.line <= file.last:
                struggle.worked += passed
            struggle.seen = look.at
        self._files[file.path] = look.at, struggles
        return struggles

    def _tell(
        self, file: File, fault: Fault, kind: str, struggle: _Struggle, look: Look, step: SuggestedAction
    ) -> Noticed:
        at = look.time(struggle.appeared)
        since = f"It came up{at and f' at {at}'} in {file.name}"
        if struggle.returned:
            times = {1: "once", 2: "twice"}.get(struggle.returned, count(struggle.returned, "time"))
            since += f", went {times}, and is back."
        else:
            since += " and has been there since."
        hurried = struggle.worked < self.WAIT and struggle.returned < self.OFTEN
        return Noticed(
            rule=self.name,
            about=f"{file.path}\n{kind}",
            headline=f"The same error for {_span(struggle.worked)}.",
            summary=f"{file.name}, line {fault.line}: {_first_line(fault.message)}",
            step=step,
            reasons=(since, _why_this(fault)),
            why_now=(SOONER,) if hurried else (),
        )


def _kind(fault: Fault) -> str:
    """The same for the same mistake, though a name in it or its line has changed."""

    message = re.sub(r"\"[^\"]*\"|'[^']*'|`[^`]*`|“[^”]*”|‘[^’]*’|\d+", "…", fault.message)
    return f"{fault.source}\n{fault.code}\n{' '.join(message.split())}"


# -- a problem that is judged wrong again and again -------------------------


class HardProblem:
    """The third failed attempt at one problem, when a page explains what it is about.

    The second is enough for somebody who has said that it is hard going, or who has been
    at it for long since the first.
    """

    name: ClassVar[Name] = "hard problem"
    FAILED = 3
    SOON = 2
    LONG = 20 * MINUTE
    FORGET = 4 * HOUR
    """Whoever comes back to a problem after so long begins anew with it."""

    def __init__(self) -> None:
        self._first: dict[str, tuple[float, float]] = {}
        """For each problem of the last hours when it was first judged wrong, and seen last."""
        self.hard: Sequence[HardGoing] = ()

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        del passed
        self.hard = ()
        attempt = look.attempt
        if attempt is None or not attempt.problem_id or attempt.accepted:
            return ()
        failed = attempt.wrong_answer_count
        if not failed:
            return ()
        since = self._failed_first(attempt.problem_id, look.at)
        if failed < self.SOON or attempt.last_submission_result is None or not look.working:
            return ()
        self.hard = [HardGoing(attempt.problem_id, since, failed=failed)]
        long = look.at - since >= self.LONG
        if failed < (self.SOON if long or look.going.hard else self.FAILED):
            return ()
        found = page_about_topic(attempt.tags)
        if found is None:
            return ()
        topic, page = found
        times = count(failed, "failed attempt").capitalize()
        named = attempt.title and len(attempt.title.split()) <= 8
        return [
            Noticed(
                rule=self.name,
                about=attempt.problem_id,
                headline=f"{times} at {attempt.title}." if named else f"{times}.",
                summary=f"LeetCode files it under {topic}. This page explains the idea.",
                step=_open(page.title, page.url),
                reasons=(
                    f"Your last submission was judged “{attempt.last_submission_result.value}”.",
                    "The page is about the method, not about this problem.",
                ),
                why_now=(SOONER,) if failed < self.FAILED and not long else (),
            )
        ]

    def _failed_first(self, problem: str, at: float) -> float:
        self._first = {
            name: times for name, times in self._first.items() if at - times[1] < self.FORGET
        }
        first, _ = self._first.get(problem, (at, at))
        self._first[problem] = first, at
        return first


# -- somewhere else than they set out for -----------------------------------


@dataclass(frozen=True, slots=True)
class _Place:
    """Where somebody was at work."""

    at: float
    what: File | Page


class Adrift:
    """A goal, and for ten minutes nothing but pages that have nothing to do with it.

    Watching a video takes no key, so it is enough that somebody is there. After long work
    it is a break, and has time. So has whoever comes from a break and has not begun again.
    """

    name: ClassVar[Name] = "adrift"
    WAIT = 10 * MINUTE
    BREAK = 20 * MINUTE
    EARNED = 50 * MINUTE
    BACK = 3 * MINUTE
    """Of work elsewhere, and they are not adrift any more."""
    SETTLED = 2 * MINUTE
    """In one place, and it is where they were at work."""
    STALE = 2 * HOUR

    def __init__(self) -> None:
        self._goal = ""
        self._sites: dict[str, float] = {}
        self._back = 0.0
        self._here = ""
        self._stayed = 0.0
        self._wait = self.WAIT
        self._place: _Place | None = None

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        if look.goal != self._goal:
            self._goal, self._sites, self._back = look.goal, {}, 0.0
        file = look.file if look.front == "editor" else None
        page = look.page if look.front == "browser" else None
        away = page is not None and page.kind in AWAY and not _shares_a_word(look.goal, page.title)
        here = file.path if file else (page.host if away else page.digest) if page else ""
        passed = passed if here == self._here else 0.0
        self._stayed = self._stayed + passed if here == self._here else 0.0
        self._here = here
        if page is not None and away:
            self._back = 0.0
            if not self._sites:
                at_work = self.BACK <= look.going.worked < self.EARNED
                self._wait = self.WAIT if at_work else self.BREAK
            if look.present:
                self._sites[page.host] = self._sites.get(page.host, 0.0) + passed
            return self._tell(look)
        if look.working:
            self._back += passed
            what = file or page
            if what is not None and self._stayed >= self.SETTLED:
                self._place = _Place(look.at, what)
        if self._back >= self.BACK:
            self._sites.clear()
        return ()

    def _tell(self, look: Look) -> Sequence[Noticed]:
        away, place = sum(self._sites.values()), self._place
        if not look.goal or away < self._wait or place is None or look.at - place.at > self.STALE:
            return ()
        if isinstance(place.what, Page) and place.what.tab not in {page.tab for page in look.pages}:
            return ()
        sites = sorted(self._sites, key=lambda site: -self._sites[site])[:3]
        spent = _span(sum(self._sites[site] for site in sites)).capitalize()
        return [
            Noticed(
                rule=self.name,
                about=look.goal,
                headline=f"{spent} on {listed(sites)}.",
                summary=f"On now: {look.goal}",
                step=_go_to(place.what),
                reasons=(
                    "You said what you are working on. Nothing in the titles there is about it.",
                    f"You were last at work here {_ago(look.at - place.at)}.",
                ),
            )
        ]


def _shares_a_word(goal: str, title: str) -> bool:
    title = title.lower()
    named = set(re.findall(r"\w+", title))
    # Scripts without spaces come as one long word, so there a part is enough.
    return any(
        word in title if not word.isascii() else len(word) > 3 and word in named
        for word in re.findall(r"\w+", goal.lower())
    )


# -- back and forth between many tabs ---------------------------------------


@dataclass(frozen=True, slots=True)
class _Stay:
    """With one page: when last, and for how many seconds all in all."""

    at: float
    stayed: float


class Scattered:
    """Eight tabs in four minutes, and one that is open where they had stayed not long ago."""

    name: ClassVar[Name] = "scattered"
    WINDOW = 4 * MINUTE
    MANY = 8
    STAYED = 3 * MINUTE
    STALE = 2 * HOUR

    def __init__(self) -> None:
        self._in_front: deque[tuple[float, str]] = deque()
        self._stays: dict[str, _Stay] = {}

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        page = look.page if look.front == "browser" else None
        if page is None:
            return ()
        same = bool(self._in_front) and self._in_front[-1][1] == page.digest
        self._in_front.append((look.at, page.digest))
        while look.at - self._in_front[0][0] > self.WINDOW:
            self._in_front.popleft()
        pages = {page.digest: page for page in look.pages}
        self._stays = {
            name: stay for name, stay in self._stays.items()
            if name in pages and look.at - stay.at <= self.STALE
        }
        if same and look.working:
            before = self._stays.get(page.digest)
            self._stays[page.digest] = _Stay(look.at, passed + (before.stayed if before else 0.0))
        seen = len({name for _, name in self._in_front})
        if seen < self.MANY or not look.working:
            return ()
        longest = max(
            (
                name for name, stay in self._stays.items()
                if name != page.digest and stay.stayed >= self.STAYED and pages[name].kind not in AWAY
            ),
            key=lambda name: self._stays[name].stayed,
            default=None,
        )
        if longest is None:
            return ()
        stayed = _span(self._stays[longest].stayed)
        return [
            Noticed(
                rule=self.name,
                about=longest,
                headline=f"{count(seen, 'page').capitalize()} in {_span(self.WINDOW)}.",
                summary=f"There is one you had stayed with for {stayed}.",
                step=_go_to(pages[longest]),
                reasons=("Of all the pages that are open, this one was in front the longest while you worked.",),
            )
        ]


# -- steps ------------------------------------------------------------------


def _open(title: str, url: str) -> SuggestedAction:
    return SuggestedAction(action_type="open_url", target=url, label=title)


def _explain(fault: Fault) -> SuggestedAction | None:
    page = page_about_error(fault.source, fault.code)
    if page is not None:
        return _open(page.title, page.url)
    words = search_for(fault.source, fault.code, fault.message)
    return None if not words else SuggestedAction(
        action_type="search_error", target=words, label=f"Search for {words}"
    )


def _why_this(fault: Fault) -> str:
    """Why this step is one that can help."""

    page = page_about_error(fault.source, fault.code)
    if page is None:
        return "Cortex knows no page about it, so it offers a search."
    name, _, manual = page.title.rpartition(" in the ")
    return f"The {manual} {'have' if manual.endswith('s') else 'has'} a page about {name}."


def _go_to(place: File | Page) -> SuggestedAction:
    if isinstance(place, Page):
        title = place.title or place.host
        return SuggestedAction(
            action_type="highlight_tab", label=title[:200],
            metadata={
                "tab_id": place.tab, "page": place.digest, "tab_title": title, "site": place.site,
            },
        )
    return SuggestedAction(
        action_type="resume_last_active_file", target=f"{place.path}:{place.line}",
        label=f"{place.name}, line {place.line}"[:200],
    )


# -- words ------------------------------------------------------------------


def _span(seconds: float) -> str:
    return duration(round(seconds * 1000))


def _ago(seconds: float) -> str:
    return ago(round(seconds * 1000))


def _first_line(message: str, longest: int = 140) -> str:
    lines: Iterable[str] = (line.strip() for line in message.splitlines())
    line = next((line for line in lines if line), "")
    return line if len(line) <= longest else f"{line[: longest - 1].rstrip()}…"
