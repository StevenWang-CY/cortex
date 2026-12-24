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
from cortex.services.estimate import role_of_page
from cortex.services.noticing.about import is_about
from cortex.services.noticing.look import Fault, File, Going, Look, Page
from cortex.services.noticing.pages import page_about_error, page_about_topic, search_for
from cortex.services.presentation.words import count, duration, listed
from cortex.services.steps import go_to_tab, open_page, search, show_line

MINUTE = 60.0
HOUR = 60 * MINUTE

AWAY = frozenset({"video", "social", "entertainment"})
"""Kinds of pages that few people set out for when they name a goal."""

Name = Literal["same error", "hard problem", "adrift", "scattered"]


@dataclass(frozen=True, slots=True)
class Question:
    """What somebody could be asked who may know better than the rule what helps."""

    text: str
    """What exactly it is, on one line. The card says less of it."""
    file: str = ""
    """If it is an error: where, with its folders and the line. The lines around it may say more."""
    line: int = 0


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
    why_step: str = ""
    """Why this step can help. Whoever takes another one has no use for that."""
    question: Question | None = None
    """``None``: the rule knows the exact place somebody was at, and nobody can know that better."""
    why_now: tuple[str, ...] = ()
    """What has moved the moment, if that was something about the person. Only the card on this Mac
    says it: it is told to nobody who is asked for a better plan."""


SOONER = "Sooner than usual, because you said that it is hard going."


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
    """With one error in one file."""

    appeared: float
    old: bool
    """It was there when they opened the file. They may well know about it."""
    seen: float
    worked: float = 0.0
    """Seconds of work with it in sight."""
    missing: float = 0.0
    """Seconds for which the file was seen without it since then."""
    returned: int = 0


class SameError:
    """An error that appeared while somebody was working, and is still there.

    Errors come and go while a line is being written. Only one that stays in sight
    of somebody who goes on working is one they are stuck on. With another name in its
    message it is another error. A file full of errors is broken in some other way, and
    says nothing about any one of them.

    Half of all errors are gone within a few minutes. Whoever has said that it is hard
    going is told sooner. Whoever has been with one thing for long may be writing past it,
    and is left alone for longer. But if something they ran has failed since, they have run
    into it.
    """

    name: ClassVar[Name] = "same error"
    WAIT = 8 * MINUTE
    SOON = 5 * MINUTE
    LATE = 20 * MINUTE
    GONE = MINUTE
    """If the file was seen without it for so long and it is there again, it has come back."""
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
        # Of several that say the same, the one next to what they look at counts.
        by_distance = sorted(file.faults, key=lambda fault: -abs(fault.line - file.line))
        faults = {_exactly(fault): fault for fault in by_distance}
        struggles = self._follow(file, faults, look, passed)
        if not look.working or len(file.faults) > self.MOST:
            return ()
        stuck = [error for error in faults if not struggles[error].old]
        stuck.sort(key=lambda error: -struggles[error].worked)
        self.hard = [
            HardGoing(f"{file.path}\n{error}", struggle.appeared, minutes=int(struggle.worked // MINUTE))
            for error in stuck
            if (struggle := struggles[error]).worked >= self.WAIT
        ]
        return [
            self._tell(file, faults[error], struggles[error], look, step)
            for error in stuck
            if struggles[error].worked >= self._wait(struggles[error], look.going)
            and (step := _explain(faults[error])) is not None
        ]

    def _wait(self, struggle: _Struggle, going: Going) -> float:
        if going.hard:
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
            error: struggle for error, struggle in before[1].items()
            if look.at - struggle.seen < self.FORGET
        }
        for error, struggle in struggles.items():
            if error not in faults:
                struggle.missing += passed
        for error, fault in faults.items():
            struggle = struggles.setdefault(error, _Struggle(look.at, before is None, look.at))
            struggle.returned += struggle.missing >= self.GONE
            # It was there at the last look as well.
            there = 0 < look.at - struggle.seen <= passed
            if there and look.working and file.first <= fault.line <= file.last:
                struggle.worked += passed
            struggle.seen, struggle.missing = look.at, 0.0
        self._files[file.path] = look.at, struggles
        return struggles

    def _tell(
        self, file: File, fault: Fault, struggle: _Struggle, look: Look, step: SuggestedAction
    ) -> Noticed:
        worked, since = struggle.worked, look.at - struggle.appeared
        came = f"The error came up{_at(look, struggle.appeared)} in {file.name}, "
        if struggle.returned:
            times = {1: "once", 2: "twice"}.get(struggle.returned, count(struggle.returned, "time"))
            came += f"went {times}, and is back."
        else:
            came += "and has been there since."
        reasons = [came]
        if since - worked >= 2 * MINUTE:
            reasons.append(f"You have worked with it in sight for {_span(worked)} of that time.")
        return Noticed(
            rule=self.name,
            about=f"{file.path}\n{_alike(fault)}",
            headline=f"The same error for {_span(worked)}.",
            summary=f"{file.name}, line {fault.line}: {_first_line(fault.message)}",
            step=step,
            reasons=tuple(reasons),
            why_step=_why_this(fault),
            question=Question(f"{file.name}, {fault.in_full}", file.path, fault.line),
            why_now=(SOONER,) if worked < self.WAIT else (),
        )


def _exactly(fault: Fault) -> str:
    """The same for the same error, on whatever line it is by now."""

    return f"{fault.source}\n{fault.code}\n{' '.join(fault.message.split())}"


def _alike(fault: Fault) -> str:
    """The same for all that differ only in a name or a number. The page about them is the same, so
    whoever did not want it for one of them does not want it for the next."""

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
        judged = f"last submission was judged “{attempt.last_submission_result.value}”."
        which = f"{' '.join(attempt.title.split())}, on" if attempt.title else "A problem on"
        named = attempt.title and len(attempt.title.split()) <= 8
        return [
            Noticed(
                rule=self.name,
                about=attempt.problem_id,
                headline=f"{times} at {attempt.title}." if named else f"{times}.",
                summary=f"LeetCode files it under {topic}. This page explains the idea.",
                step=open_page(page.url, page.title),
                reasons=(f"Your {judged}",),
                why_step="The page is about the method, not about this problem.",
                question=Question(f"{which} LeetCode, filed under {topic}. The {judged}"),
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

    Watching a video takes no key, so it is enough that somebody is there. After long work it is a
    break, and has time. So has whoever comes from a break and has not begun again, and so has a
    video: its title may just not say that it is about the goal. Whoever was away for half an hour
    is not adrift at all until they have begun again: their break is not over.
    """

    name: ClassVar[Name] = "adrift"
    WAIT = 10 * MINUTE
    BREAK = 20 * MINUTE
    EARNED = 50 * MINUTE
    LONG = 30 * MINUTE
    BACK = 3 * MINUTE
    """Of work elsewhere, and they have begun, and are not adrift any more."""
    SETTLED = 2 * MINUTE
    """In one place, and it is where they were at work."""
    STALE = 2 * HOUR

    def __init__(self) -> None:
        self._goal = ""
        self._sites: dict[str, float] = {}
        self._back = 0.0
        self._begun = False
        self._worked = 0.0
        """Since their last break, as it was at the last look."""
        self._here = ""
        self._stayed = 0.0
        self._wait = self.WAIT
        self._place: _Place | None = None

    def see(self, look: Look, passed: float) -> Sequence[Noticed]:
        if look.goal != self._goal:
            self._goal, self._sites, self._back = look.goal, {}, 0.0
        if look.going.worked < self._worked and look.going.rested >= self.LONG:
            self._sites, self._back, self._begun = {}, 0.0, False
        self._worked = look.going.worked
        file = look.file if look.front == "editor" else None
        page = look.page if look.front == "browser" else None
        away = page is not None and page.kind in AWAY and not is_about(page.title, look.goal)
        here = file.path if file else (page.host if away else page.digest) if page else ""
        passed = passed if here == self._here else 0.0
        self._stayed = self._stayed + passed if here == self._here else 0.0
        self._here = here
        if page is not None and away:
            self._back = 0.0
            if not self._sites:
                at_work = self.BACK <= look.going.worked < self.EARNED
                self._wait = self.WAIT if at_work else self.BREAK
            if page.kind == "video":
                self._wait = self.BREAK
            if look.present:
                self._sites[page.host] = self._sites.get(page.host, 0.0) + passed
            return self._tell(look)
        if look.working:
            self._back += passed
            what = file or page
            if what is not None and self._stayed >= self.SETTLED and _is_work(what):
                self._place = _Place(look.at, what)
        if self._back >= self.BACK:
            self._begun = True
            self._sites.clear()
        return ()

    def _tell(self, look: Look) -> Sequence[Noticed]:
        away, place = sum(self._sites.values()), self._place
        if not look.goal or not self._begun or away < self._wait:
            return ()
        if place is None or look.at - place.at > self.STALE:
            return ()
        if isinstance(place.what, Page) and place.what.tab not in {page.tab for page in look.pages}:
            return ()
        sites = sorted(self._sites, key=lambda site: -self._sites[site])[:3]
        spent = _span(sum(self._sites[site] for site in sites)).capitalize()
        where = f"in {place.what.name}" if isinstance(place.what, File) else "on that page"
        return [
            Noticed(
                rule=self.name,
                about=look.goal,
                headline=f"{spent} on {listed(sites)}.",
                summary=f"On now: {look.goal}",
                step=_go_to(place.what),
                reasons=(f"You were last at work {where}{_at(look, place.at)}.",),
            )
        ]


def _is_work(place: File | Page) -> bool:
    """Whoever has stayed with mail, chat or the calendar was not at work there, as far as anybody
    can tell."""

    return isinstance(place, File) or role_of_page(place.kind, place.site) != "aside"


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
                if name != page.digest and stay.stayed >= self.STAYED and _is_work(pages[name])
            ),
            key=lambda name: self._stays[name].stayed,
            default=None,
        )
        if longest is None:
            return ()
        before = self._stays[longest]
        return [
            Noticed(
                rule=self.name,
                about=longest,
                headline=f"{count(seen, 'page').capitalize()} in {_span(self.WINDOW)}.",
                summary=f"There is one you had stayed with for {_span(before.stayed)}.",
                step=_go_to(pages[longest]),
                reasons=(f"You were last on it{_at(look, before.at)}.",),
            )
        ]


# -- steps ------------------------------------------------------------------


def _explain(fault: Fault) -> SuggestedAction | None:
    page = page_about_error(fault.source, fault.code)
    if page is not None:
        return open_page(page.url, page.title)
    words = search_for(fault.source, fault.code, fault.message)
    return search(words) if words else None


def _why_this(fault: Fault) -> str:
    """Why this step is one that can help."""

    page = page_about_error(fault.source, fault.code)
    if page is None:
        return "Cortex knows no page about it, so it offers a search."
    name, _, manual = page.title.rpartition(" in the ")
    return f"The {manual} {'have' if manual.endswith('s') else 'has'} a page about {name}."


def _go_to(place: File | Page) -> SuggestedAction:
    if isinstance(place, File):
        return show_line(place.path, place.line)
    title = place.title or place.host
    return go_to_tab(place.tab, page=place.digest, title=title, site=place.site)


# -- words ------------------------------------------------------------------


def _span(seconds: float) -> str:
    return duration(round(seconds * 1000))


def _at(look: Look, moment: float) -> str:
    """" at 9:03". By the clock it is still true when somebody reads it later."""

    time = look.time(moment)
    return time and f" at {time}"


def _first_line(message: str, longest: int = 140) -> str:
    lines: Iterable[str] = (line.strip() for line in message.splitlines())
    line = next((line for line in lines if line), "")
    return line if len(line) <= longest else f"{line[: longest - 1].rstrip()}…"
