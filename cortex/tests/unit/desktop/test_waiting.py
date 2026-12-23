"""When somebody is told that there is a wait, and when that nobody will answer any more."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QObject

from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.tests.support.desktop import passes, until


class Asked:
    """Somebody asked something, and notes what they are told about it."""

    def __init__(self, *, lost_ms: int = 0) -> None:
        self.here = QObject()
        self.wait = Waiting(self.here, lost_ms=lost_ms)
        self.told: list[str] = []
        self.wait.slow.connect(lambda: self.told.append(self.wait.stage))
        self.wait.lost.connect(lambda: self.told.append(self.wait.stage))


@pytest.fixture
def soon(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "SLOW_MS", 20)
    monkeypatch.setattr(Waiting, "LOST_MS", 80)


def test_nobody_sees_a_wait_before_they_could_read_it_and_none_lasts_longer_than_five_seconds() -> None:
    assert (Waiting.SLOW_MS, Waiting.LOST_MS) == (400, 5_000)


def test_first_it_is_a_wait_and_then_it_was_in_vain(soon: None) -> None:
    asked = Asked()
    assert not asked.wait.on and asked.wait.stage == ""
    asked.wait.begin()
    assert asked.wait.on and asked.told == [], "nobody has noticed anything yet"
    until(lambda: asked.wait.stage == "lost")
    assert asked.told == ["long", "lost"] and not asked.wait.on


@pytest.mark.parametrize("noticed", [False, True])
def test_after_the_answer_nothing_more_is_said(soon: None, noticed: bool) -> None:
    asked = Asked()
    asked.wait.begin()
    if noticed:
        asked.wait.notice()
    asked.wait.end()
    before = list(asked.told)
    passes(0.15)
    assert asked.told == before and asked.wait.stage == "" and not asked.wait.on


def test_whoever_asks_again_begins_anew(soon: None) -> None:
    asked = Asked()
    asked.wait.begin()
    until(lambda: asked.wait.stage == "lost")
    asked.wait.begin()
    assert asked.wait.on and asked.wait.stage == "asked"
    until(lambda: asked.wait.stage == "lost")
    assert asked.told == ["long", "lost"] * 2


def test_whoever_has_pressed_try_again_is_told_at_once_and_only_once(soon: None) -> None:
    asked = Asked()
    asked.wait.begin()
    asked.wait.notice()
    assert asked.told == ["long"]
    asked.wait.notice()
    until(lambda: asked.wait.stage == "lost")
    assert asked.told == ["long", "lost"]


def test_only_a_document_in_which_it_has_changed_is_the_answer() -> None:
    asked = Asked()
    asked.wait.begin("running")
    asked.wait.hear("running")
    assert asked.wait.on, "that document was about something else"
    asked.wait.hear("paused")
    assert not asked.wait.on and asked.told == []


def test_nobody_gives_up_who_did_not_ask() -> None:
    asked = Asked()
    asked.wait.give_up()
    asked.wait.notice()
    assert asked.told == [] and asked.wait.stage == ""


def test_what_takes_longer_may_take_longer(soon: None) -> None:
    asked = Asked(lost_ms=60_000)
    asked.wait.begin()
    passes(0.15)
    assert asked.wait.stage == "long", "it has not been given up with the others"
