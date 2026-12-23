"""How undivided real work is, and what ten minutes with one thing are worth.

    python focus.py FOLDER

reads ``RLKWiC.zip`` in that folder and writes what it finds into ``numbers.json``. Eight
people let a program note every change of the window in front, for up to two months of their
own work. Here the estimate that ships with Cortex is told all of it once more, on a clock that
is turned by hand, and is asked every minute.

It is told what Cortex would be told: the site of a page, with the role that Cortex gives it, the
project in an editor, and of everything else the program. For a fifth of the time in browsers
nobody noted the address. There the title stands for the site, and is sorted by hand.

Nobody noted keys or the pointer. So a sitting ends where the screen was locked or nothing
changed for a quarter of an hour, and within it somebody counts as there. How much hangs on that
shows if only a change of the window counts as a sign of somebody.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import zipfile
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from cortex.services.estimate import Estimate, role_of_page, weeks
from cortex.services.estimate.numbers import MIDDLE

QUIET = 900.0
ENOUGH = 300
"""Minutes. Whoever has fewer does not count."""
DRAWS = 60


class Front(NamedTuple):
    start: float
    end: float
    role: str
    thing: str
    reading: bool
    program: str


# -- what was in front --------------------------------------------------------------------

BROWSERS = {"brave", "chrome", "default browser", "firefox", "msedge", "opera"}
CALLS = {"Skype", "Teams", "Zoom", "lync"}
PASSING_BY = {
    "?", "ApplicationFrameHost", "GoogleDriveFS", "ScreenClippingHost", "SearchApp", "SearchHost",
    "ShellExperienceHost", "StartMenuExperienceHost", "javaw", "msiexec", "rundll32",
}
ROLES = {
    "aside": {
        "Discord", "KMPlayer", "KMPlayer64", "OUTLOOK", "Spotify", "Telegram", "WhatsApp",
        "slack", "thunderbird",
    },
    "help": {
        "Acrobat", "Explorer", "FOXITPDFREADER", "FOXITREADER", "FoxitPDFReader", "IDMan",
        "NOTEPAD", "Notepad", "SumatraPDF", "WinRAR", "explorer", "notepad", "notepad++",
    },
    "tool": {"DB Browser for SQLite", "WindowsTerminal", "cmd", "powershell"},
}
READ = {
    "Acrobat", "FOXITPDFREADER", "FOXITREADER", "FoxitPDFReader", "KMPlayer", "KMPlayer64",
    "POWERPNT", "SumatraPDF", "WINWORD",
}
"""As ``roles.py`` has it for a Mac. Every page is there to be read."""

CALL_PAGES = re.compile(r"zoom\.us|meet\.google|jitsi|teams\.microsoft|(^|\W)(Zoom|Meet)( -|$)")
ASIDE_TITLES = re.compile(
    r"mail|outlook|telegram|whatsapp|linkedin|youtube|twitter|reddit|facebook|instagram|netflix"
    r"|twitch|spiegel|news|aparat|discord|slack|500px|posteingang|inbox",
    re.IGNORECASE,
)
HELP_TITLES = re.compile(
    r"openai|chatgpt|stack overflow|github|gitlab|wikipedia|translate|deepl|scholar"
    r"|researchgate|arxiv|geeksforgeeks|manual|w3schools|medium|pytorch|tensorflow|networkx"
    r"|geopandas|google search|google-suche",
    re.IGNORECASE,
)
ENDING = re.compile(
    r"( and \d+ more pages?| und \d+ weitere Seiten?)?( - [^-]{1,30})?"
    r"( - (Google Chrome|Microsoft Edge|Opera))$"
)

KINDS = [
    (kind, re.compile(fits.replace(r"\/", "/")))
    for kind, fits in re.findall(
        r'\["(\w+)", /(.+)/\],\n',
        (
            Path(__file__).parents[2]
            / "cortex/apps/browser_extension/worker/activity/kinds.ts"
        ).read_text(encoding="utf-8"),
    )
]
"""What the browser's extension calls a page, by its address."""


def clean(title: str) -> str:
    """Without numbers, because some titles carry prices or unread messages."""

    return " ".join(re.sub(r"[\d.,%+▲▼−()\[\]*●]+", " ", title).split())


def page(title: str, address: str) -> tuple[str, str]:
    """What role a page has, and what stands for its site."""

    name, url = clean(ENDING.sub("", title)), urlsplit(address)
    if CALL_PAGES.search(f"{url.netloc} {name}"):
        return "call", ""
    if address:
        where = f"{url.hostname}{url.path or '/'}".lower()
        kind = next((kind for kind, fits in KINDS if fits.search(where)), "other")
        return role_of_page(kind, f"{url.scheme}://{url.netloc}"), url.netloc
    if ASIDE_TITLES.search(name):
        return "aside", name
    return ("help" if HELP_TITLES.search(name) else "work"), name


def program(name: str, title: str) -> tuple[str, str]:
    """The same for a program. Only of an editor more is known: the project."""

    if name in PASSING_BY:
        return "passing", ""
    if name == "LockApp" or name in CALLS:
        return ("locked" if name == "LockApp" else "call"), ""
    if name == "pycharm64":
        return "work", f"{name}:{title.split(' – ')[0]}"
    if name == "Code":
        return "work", f"{name}:{title.split(' - ')[-2 if ' - ' in title else 0]}"
    return next((role for role, names in ROLES.items() if name in names), "work"), name


def fronts(events: pd.DataFrame) -> Iterator[Front]:
    """The browser says itself which address a title had."""

    told = events[
        (events.reporter == "cSpaces browser companion")
        & events.address.fillna("").str.startswith("http")
    ]
    times, addresses = told["at"].tolist(), told.address.tolist()
    by_title = dict(zip((clean(str(t)) for t in told.title.fillna("")), addresses, strict=True))
    windows = events[events.reporter == "window tracker"]
    starts = windows["at"].tolist()
    for start, end, name, title in zip(
        starts, [*starts[1:], starts[-1] + 60],
        windows.active_app.fillna("?"), windows.title.fillna(""), strict=True,
    ):
        title = title.replace("\u200b", "")
        if name not in BROWSERS:
            yield Front(start, end, *program(name, title), name in READ, name)
            continue
        address = by_title.get(clean(ENDING.sub("", title)), "")
        if not address:
            after = bisect_left(times, start)
            near = [i for i in (after - 1, after) if 0 <= i < len(times)]
            address = next((addresses[i] for i in near if abs(times[i] - start) < 3), "")
        yield Front(start, end, *page(title, address), True, name)


def sittings(events: pd.DataFrame) -> Iterator[list[Front]]:
    """At least a quarter of an hour each, and not mostly the shell of the system."""

    sitting: list[Front] = []
    for front in [*fronts(events), Front(0.0, 0.0, "locked", "", False, "")]:
        long = front.end - front.start > QUIET
        if front.role != "locked":
            sitting.append(front._replace(end=front.start + 300) if long else front)
        if (long or front.role == "locked") and sitting:
            shares = Counter[bool]()
            for one in sitting:
                shares[one.role == "passing"] += one.end - one.start
            if shares.total() >= QUIET and shares[True] <= shares[False]:
                yield sitting
            sitting = []


# -- what they said they were at -------------------------------------------------------


class Tasks:
    """In a side bar people chose which of their tasks they were at. Each thing they did belonged
    to one, and to that until they did the next. Nobody checked it, so it is a weak truth."""

    def __init__(self, at: list[float], task: list[object]) -> None:
        self.at, self.task = at, task

    @classmethod
    def told(cls, sessions: pd.DataFrame, events: pd.DataFrame) -> Tasks:
        at = events.set_index("id")["at"]
        rows = sorted(
            (moment, (session.context_id, session.in_context))
            for session in sessions.itertuples()
            for moment in at.reindex(map(str, ast.literal_eval(session.events_list))).dropna()
        )
        return cls([moment for moment, _ in rows], [task for _, task in rows])

    def moved(self, by: int) -> Tasks:
        """As many of them, for as long, but they say nothing about what was in front."""

        return Tasks(self.at, self.task[by:] + self.task[:by])

    def of_one(self, start: float, end: float) -> float:
        """The share of the task that had most of this time, if it is known of most of it."""

        spent = Counter[object]()
        for i in range(max(0, bisect_right(self.at, start) - 1), bisect_left(self.at, end)):
            after = self.at[i + 1] if i + 1 < len(self.at) else self.at[i] + 60
            until = min(after, self.at[i] + QUIET, end)
            spent[self.task[i]] += max(0.0, until - max(self.at[i], start))
        if spent.total() < 0.6 * (end - start):
            return float("nan")
        return max(spent.values()) / spent.total()


# -- the estimate, told all of it ------------------------------------------------------


class ByHand:
    """A clock that stands where it was put, and rows that somebody else keeps."""

    def __init__(self, fives: dict[int, tuple[int, bool]]) -> None:
        self.at = 0.0
        self.fives = fives

    def continuous_ns(self) -> int:
        return round(self.at * 1e9)

    monotonic_ns = continuous_ns

    def unix_ms(self) -> int:
        return round(self.at * 1000)

    def keep(self, fives: Iterable[tuple[int, int, bool]], *others: object) -> None:
        self.fives.update({at: (percent, aside) for at, percent, aside in fives})

    def said(self, *span: int) -> list[tuple[int, int, str, int]]:
        return []


Told = Callable[[Front], tuple[str, str]]


def play(
    sitting: list[Front], fives: dict[int, tuple[int, bool]], told: Told, there: bool
) -> Iterator[tuple[int, float, float, bool]]:
    """For every minute from the fifth on, how undivided the last five were, and whether they had
    been with one thing for ten. If not ``there``, only a change of the window shows somebody."""

    clock = ByHand(fives)
    begin, minute, on_a_call = sitting[0].start, 1, False
    clock.at = begin
    estimate = Estimate(clock, clock, str)  # type: ignore[arg-type]
    for front in sitting:
        clock.at = front.start
        role, thing = told(front)
        if role != "passing":
            on_a_call = role == "call"
            estimate.back()
            if not on_a_call:
                estimate.turn(thing, role, reading=front.reading)  # type: ignore[arg-type]
        estimate.here()
        if on_a_call:
            estimate.gone("on a call")
        while begin + 60 * minute < front.end:
            clock.at = begin + 60 * minute
            if there:
                estimate.here()
            now = estimate.now()
            if minute >= 5:
                value = float("nan") if now.undivided is None else now.undivided
                yield minute, clock.at, value, now.deep
            minute += 1


def as_told(front: Front) -> tuple[str, str]:
    return front.role, front.thing


def programs_alone(front: Front) -> tuple[str, str]:
    """Without the page and the project. Nobody knows then what a browser is good for."""

    if front.role in ("passing", "call"):
        return front.role, ""
    return ("work" if front.program in BROWSERS else front.role), front.program


class Person(NamedTuple):
    number: int
    sittings: list[list[Front]]
    tasks: Tasks


def minutes(
    people: list[Person], fives: dict[int, dict[int, tuple[int, bool]]],
    told: Told = as_told, *, there: bool = True,
) -> pd.DataFrame:
    """A row for every minute that something is known of."""

    table = pd.DataFrame(
        [
            (person.number, number, *row)
            for person in people
            for number, sitting in enumerate(person.sittings)
            for row in play(sitting, fives.setdefault(person.number, {}), told, there)
        ],
        columns=["person", "sitting", "minute", "at", "undivided", "deep"],
    )
    # H itself, whatever the middle is that the estimate goes by now.
    return table.assign(h=MIDDLE * (1 / table.undivided - 1))


# -- what is counted -------------------------------------------------------------------


def note(name: str, found: dict[str, object]) -> None:
    """Write it down beside this script, and leave what the other script has found."""

    def short(value: object) -> object:
        if isinstance(value, dict):
            return {key: short(one) for key, one in value.items()}
        if isinstance(value, tuple | list):
            return [short(one) for one in value]
        return round(float(value), 3) if isinstance(value, float) else value

    file = Path(__file__).with_name("numbers.json")
    known = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    known[name] = short(found)
    text = json.dumps(dict(sorted(known.items())), indent=2, ensure_ascii=False)
    # A list of numbers stands on one line.
    text = re.sub(r"\[[^\[\]{}]*\]", lambda row: " ".join(row[0].split()), text)
    file.write_text(text + "\n", encoding="utf-8")


def middle(table: pd.DataFrame, column: str, at: float = 0.5) -> float:
    """The value below which so much of the time lies, if everybody counts the same."""

    table = table.dropna(subset=column)
    weights = 1 / table.groupby("person").person.transform("size").to_numpy()
    order = np.argsort(table[column].to_numpy(), kind="stable")
    shares = (np.cumsum(weights[order]) - weights[order] / 2) / weights.sum()
    return float(np.interp(at, shares, table[column].to_numpy()[order]))


def of_each(table: pd.DataFrame, column: str) -> dict[str, object]:
    """The mean, if everybody counts the same, and the people one by one. For five of them that
    says more than an interval."""

    each = table.groupby("person")[column].mean()
    return {"mean": float(each.mean()), "of each": each.tolist()}


def told_apart(table: pd.DataFrame, tasks: dict[int, Tasks]) -> list[float]:
    """Of two moments of each person, one with a single task and one with several, how often is
    the first the more undivided one? A coin says 0.5. But a task can only change where the window
    does, so tasks that say nothing about the windows reach more than that."""

    chances = []
    for person, theirs in table.groupby("person"):
        share = np.array([tasks[person].of_one(at - 300, at) for at in theirs["at"]])
        ranks = theirs.undivided[~np.isnan(share)].rank()
        one = share[~np.isnan(share)] >= 0.8
        above = ranks[one].sum() - one.sum() * (one.sum() + 1) / 2
        chances.append(float(above / one.sum() / (~one).sum()) if 0 < one.sum() < one.size else np.nan)
    return chances


def after(table: pd.DataFrame, steps: tuple[int, ...]) -> pd.Series:
    """The mean of the values so many minutes later or before."""

    known = table.set_index(["person", "sitting", "minute"]).undivided.to_dict()
    places = zip(table.person, table.sitting, table.minute, strict=True)
    values = [
        [known.get((person, sitting, minute + step), np.nan) for step in steps]
        for person, sitting, minute in places
    ]
    return pd.DataFrame(values, index=table.index).mean(axis=1)


def is_best(table: pd.DataFrame) -> pd.Series:
    """Whether the quarter of an hour after each minute was in this person's best quarter."""

    mean = after(table, (5, 10, 15))
    line = mean.groupby(table.person).transform(lambda values: values.quantile(0.75))
    return (mean >= line).astype(float).where(mean.notna())


def goes_with(table: pd.DataFrame, column: str, other: str) -> float:
    return float(np.mean([rows[column].corr(rows[other]) for _, rows in table.groupby("person")]))


def spread(table: pd.DataFrame) -> dict[str, float]:
    """How the values of five minutes each lie, for months that are made up in tests."""

    own = table[table.minute % 5 == 0].dropna(subset="undivided")
    value = own.undivided - own.groupby("person").undivided.transform("mean")
    place = own.assign(value=value).set_index(["person", "sitting", "minute"]).value
    next_one = place.reindex([(p, s, m + 5) for p, s, m in place.index]).to_numpy()
    both = np.isfinite(next_one)
    alone = (own.undivided > 0.999).groupby(own.person).mean()
    return {
        "spread": float(value.std()),
        "one goes with the next": float(np.corrcoef(place[both], next_one[both])[0, 1]),
        "exactly one thing": float(alone.mean()),
    }


def deepest_hours(fives: dict[int, tuple[int, bool]]) -> tuple[int, int]:
    """On how many days enough was known of the same two hours, and on how many Mondays the
    estimate that ships found something."""

    at_work = ((at, percent / 100) for at, (percent, aside) in fives.items() if not aside)
    days = weeks.by_day(at_work, ZoneInfo("Europe/Berlin"))
    known = max(
        sum(weeks.deeper(day, hour) is not None for day in days.values()) for hour in weeks.BLOCKS
    )
    asked = [min(days) + timedelta(weeks=n) for n in range((max(days) - min(days)).days // 7 + 2)]
    return known, sum(weeks.find(days, day) is not None for day in asked)


def main() -> None:
    archive = zipfile.ZipFile(Path(sys.argv[1]) / "RLKWiC.zip")
    people = []
    for number in range(1, 9):
        events, sessions = (
            pd.read_csv(BytesIO(archive.read(f"RLKWiC/p{number}/{name}.csv")), dtype={"id": str})
            for name in ("events", "sessions")
        )
        events = events.assign(at=events.timestamp_received / 1000).sort_values("at", kind="stable")
        people.append(Person(number, [*sittings(events)], Tasks.told(sessions, events)))
    fives: dict[int, dict[int, tuple[int, bool]]] = {}
    table = minutes(people, fives)
    enough = table.groupby("person").undivided.count() >= ENOUGH
    people = [person for person in people if enough.get(person.number)]
    table = table[table.person.isin([person.number for person in people])]
    table = table.assign(after=is_best(table), half=after(table, (-10, -5, 0, 5, 10, 15)))
    known = table.dropna(subset="undivided")
    only_changes = minutes(people, {}, there=False)
    alone = table.assign(undivided=minutes(people, {}, programs_alone).undivided.to_numpy())

    note("undivided", {
        "data": "RLKWiC",
        "middle": round(middle(table, "h"), 2),
        "middle of each": known.groupby("person").h.median().tolist(),
        "quarters": [middle(table, "h", at) for at in (0.25, 0.75)],
        "people": len(people),
        "sittings": len(known.groupby(["person", "sitting"])),
        "minutes": len(known),
        "if only a change of the window shows somebody": {
            "middle": round(middle(only_changes, "h"), 2),
            "middle of each": only_changes.groupby("person").h.median().tolist(),
        },
        "goes with how the half hour turned out": {
            "as Cortex is told": goes_with(table, "undivided", "half"),
            "with programs alone": goes_with(alone, "undivided", "half"),
        },
        "fives": spread(table),
    })
    note("deep", {
        "data": "RLKWiC",
        "share of the time": of_each(table, "deep"),
        "the same if only a change of the window shows somebody": of_each(only_changes, "deep"),
        "the quarter of an hour after it is one of their best quarter": of_each(
            table[table.deep].dropna(subset="after"), "after"
        ),
    })

    tasks = {person.number: person.tasks for person in people}
    dice = np.random.default_rng(1)
    nothing = np.array([
        told_apart(known, {
            number: theirs.moved(int(dice.integers(200, len(theirs.at) - 200)))
            for number, theirs in tasks.items()
        })
        for _ in range(DRAWS)
    ])
    real = np.array(told_apart(known, tasks))
    shares = [tasks[row.person].of_one(row.at - 300, row.at) for row in known.itertuples()]
    note("their own tasks", {
        "data": "RLKWiC",
        "minutes with several of them": int(np.sum(np.array(shares) < 0.8)),
        "tells one from several": {"mean": float(real.mean()), "of each": real.tolist()},
        "the same with tasks that say nothing": {
            "mean": float(np.nanmean(nothing)), "of each": np.nanmean(nothing, axis=0).tolist(),
        },
    })
    hours = [deepest_hours(fives[person.number]) for person in people]
    note("deepest hours", {
        "data": "RLKWiC",
        "days on which the same two hours were known, of each": [days for days, _ in hours],
        "days it needs": weeks.AT_LEAST,
        "Mondays on which something was found": sum(found for _, found in hours),
    })


if __name__ == "__main__":
    main()
