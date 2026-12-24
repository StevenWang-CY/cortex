"""What every surface says at one moment, and whether they all say the same.

The daemon composes each document once, with all its words. So whatever a surface shows can be held
against the last document that everybody was told.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtWidgets import QWidget

from cortex.libs.schemas.views import DayView, SuggestionView
from cortex.tests.support.desktop import passes, until
from cortex.tests.support.reading import read
from cortex.tests.together.beside import Page
from cortex.tests.together.whole import Whole

_SITES_WAIT = re.compile(r"\bsites? waits? until\b")
"""In the popup that stands where the day has its second line."""
_HOURS = {*map(str, range(25)), "noon", "midnight"}
_TELL_THE_DAY = ("window", "menu", "newtab", "popup", "panel", "status bar")
_WITHIN = 3.0
"""Seconds. The clock goes on while the popup opens, so another day may be on its way just then, and
whoever is asked first has not heard of it yet. After this everybody has, on a slow Mac as well."""


@dataclass(frozen=True, slots=True)
class Moment:
    """``places`` are the words of each surface that shows anything, by its name."""

    at: str
    step: str
    day: DayView
    suggestion: SuggestionView | None
    places: Mapping[str, tuple[str, ...]]
    pages: Mapping[str, Page]
    bar: tuple[str, ...]
    """What the status bar of the editor says, and what it says to a pointer that rests on it."""
    boxes: tuple[str, ...]
    mark: str
    """The name of the mark in the toolbar of the browser."""


@dataclass(slots=True)
class Table:
    """Asks all of them after each step. A story goes on only if they agree."""

    whole: Whole
    moments: list[Moment] = field(default_factory=list)

    def looks(self, step: str, *also: str) -> Moment:
        """``also`` names pages beside those that are always there."""

        whole, beside = self.whole, self.whole.beside
        whole.comes_to_rest()
        until(lambda: beside.browser()["rev"] >= whole.day.rev, 10)
        beside.popup()
        whole.comes_to_rest()
        moment, end = self._as_it_is(step, also), time.monotonic() + _WITHIN
        while (wrong := list(differences(moment))) and time.monotonic() < end:
            passes(0.05)
            moment = self._as_it_is(step, also)
        beside.closes("popup")
        self.moments.append(moment)
        assert not wrong, "\n".join([f"after {step!r} at {moment.at}:", *wrong])
        return moment

    def _as_it_is(self, step: str, also: Sequence[str]) -> Moment:
        whole, beside = self.whole, self.whole.beside
        pages = {name: beside.page(name) for name in ("popup", "newtab", "panel", *also)}
        app, editor = whole.app, beside.editor()
        windows = {
            "window": app.life.windows._main, "card": app.card, "request": app.life.windows._request,
        }  # fmt: skip
        return Moment(
            whole.now, step, whole.day, whole.suggestion,
            {
                **{name: _words_of(window) for name, window in windows.items()},
                "menu": tuple(app.menu()), **{name: page.words for name, page in pages.items()},
            },
            pages, tuple(f"{one['text']} {one['tooltip']}" for one in editor["bar"]),
            tuple(editor["boxes"]), beside.browser()["mark"],
        )  # fmt: skip

    def writes_down(self, name: str) -> None:
        """For whoever wants to read it, into the folder that ``TABLE`` names."""

        if folder := os.environ.get("TABLE"):
            Path(folder).mkdir(parents=True, exist_ok=True)
            Path(folder, f"{name}.md").write_text("\n".join(map(_as_told, self.moments)))


def _words_of(window: QWidget | None) -> tuple[str, ...]:
    if window is None or not window.isVisible():
        return ()
    return tuple(one.words for one in read(window))


# -- do they say the same -------------------------------------------------------------


def differences(moment: Moment) -> Iterator[str]:
    """Each in a sentence."""

    yield from _about_the_day(moment)
    if (view := moment.suggestion) is not None and not moment.day.hide_words:
        yield from _about_the_suggestion(moment, view)
    elif moment.places["card"]:
        yield f"there is a card, and nothing to say: {moment.places['card']}"
    yield from _about_the_pause(moment)
    for name, words in moment.places.items():
        for one in words:
            if one.endswith("…") and name != "menu" or "didn’t answer" in one:
                yield f"{name} still waits: {one!r}"
    if len(lines := {page.line for page in moment.pages.values() if page.line}) > 1:
        yield f"the line is read out in several ways: {lines}"
    if moment.boxes:
        yield f"the editor shows a box: {moment.boxes}"


def _about_the_day(moment: Moment) -> Iterator[str]:
    day, places = moment.day, {**moment.places, "status bar": moment.bar}
    # A card takes the place of the day where there is room for one thing only.
    if moment.suggestion is not None and not day.hide_words:
        places = {name: words for name, words in places.items() if name not in ("popup", "panel")}
    for name in _TELL_THE_DAY:
        # A window can be closed.
        if (words := places.get(name)) is None or (name == "window" and not words):
            continue
        said = [day.title, *day.told] if name not in ("menu", "status bar") else [day.title]
        if not (name == "popup" and _SITES_WAIT.search(" ".join(words))):
            said.append(day.detail)
        yield from _lacks(name, words, said)


def _about_the_suggestion(moment: Moment, view: SuggestionView) -> Iterator[str]:
    choices = [view.main, *view.asides]
    said = [view.title, view.text, *(step.text for step in view.steps)]
    said += [choice.label for choice in choices if choice is not None]
    for name in ("card", "popup", "panel"):
        # The card steps aside while somebody reads what Claude would get about it.
        if name != "card" or not moment.places["request"]:
            yield from _lacks(name, moment.places[name], said)


def _about_the_pause(moment: Moment) -> Iterator[str]:
    quieted = moment.day.quieted
    if quieted is not None and quieted.kind == "quiet":
        with_room = {**moment.places, "status bar": moment.bar}
        if moment.suggestion is not None:
            with_room = {name: words for name, words in with_room.items() if name not in ("popup", "panel")}
        for name in _TELL_THE_DAY:
            if words := with_room.get(name):
                yield from _lacks(name, words, [quieted.title])
    is_held = quieted is not None and quieted.kind != "quiet"
    for name, page in moment.pages.items():
        if page.line and page.marker_is_parted is not is_held:
            yield f"{name}: the marker on the line is {'not ' if is_held else ''}parted"
        if name != "panel" and page.mark_is_parted is not is_held:
            yield f"{name}: the mark of the app is {'not ' if is_held else ''}parted"


def _lacks(name: str, words: tuple[str, ...], said: list[str]) -> Iterator[str]:
    there = _plain(" ".join(words))
    for one in said:
        if _plain(one) not in there:
            yield f"{name} lacks {one!r}: {' / '.join(words)[:260]}"


def _plain(words: str) -> str:
    """Without what a surface may do its own way: where a line ends, and the full stop of a title."""

    return re.sub(r"[\s\u2060\u200b]+", "", words).rstrip(".")


def _as_told(moment: Moment) -> str:
    rows = {
        **moment.places, "status bar": moment.bar, "toolbar": (moment.mark,),
        "window": tuple(one for one in moment.places["window"] if one not in _HOURS),
    }  # fmt: skip
    told = [f"### {moment.at}  {moment.step}\n", "| Where | What it says |", "| --- | --- |"]
    for name, words in rows.items():
        if words:
            told.append(f"| {name} | {' / '.join(' / '.join(words).split(chr(10))).replace('|', '¦')} |")
    return "\n".join([*told, ""])


__all__ = ["Moment", "Table", "differences"]
