"""What is read out to those who do not look at the screen, and when."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent

from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.tests.support.desktop import shown


class VoiceOver:
    """Somebody listens, and this is what they hear."""

    on = True

    def __init__(self) -> None:
        self.heard: list[str] = []

    def isActive(self) -> bool:  # noqa: N802
        return self.on

    def updateAccessibility(self, event: QAccessibleAnnouncementEvent) -> None:  # noqa: N802
        assert event.type() is QAccessible.Event.Announcement
        self.heard.append(event.message())


@pytest.fixture
def voice(monkeypatch: pytest.MonkeyPatch) -> VoiceOver:
    made = VoiceOver()
    monkeypatch.setattr(text, "QAccessible", made)
    return made


def test_a_change_is_read_out_once_and_only_where_that_was_asked_for(voice: VoiceOver) -> None:
    clock, result, away = LiveText("14:26"), LiveText("Waiting", aloud=True), LiveText("", aloud=True)
    shown(clock, result)
    clock.tell("14:27")
    result.tell("Done")
    result.tell("Done")
    away.tell("Nobody has put this anywhere")
    assert voice.heard == ["Done"]


def test_figures_are_read_out_in_words(voice: VoiceOver) -> None:
    left = LiveText("2:15 left", aloud=True)
    shown(left)
    left.tell("2:00 left", "two minutes left")
    assert voice.heard == ["two minutes left"] and left.accessibleName() == "two minutes left"


def test_what_is_up_is_read_out_when_it_happens(voice: VoiceOver) -> None:
    notice, state, address = Notice(), StateView("One moment."), Field("Address")
    shown(notice, state, address)
    assert voice.heard == [], "what was there from the beginning is read by whoever comes to it"
    notice.tell("Saved.")
    state.tell("Cortex isn’t running on this Mac.", "Your day so far is safe.", "Start Cortex")
    address.refuse("That is not an address.")
    assert voice.heard == [
        "Saved.", "Cortex isn’t running on this Mac. Your day so far is safe.",
        "That is not an address.",
    ]


def test_a_state_is_read_out_once_and_only_where_it_can_be_seen(voice: VoiceOver) -> None:
    state, away = StateView("One moment."), StateView("One moment.")
    shown(state)
    for _ in range(2):
        state.tell("Nothing yet.", "Your days will be listed here.")
        away.tell("Nothing yet.")
    assert voice.heard == ["Nothing yet. Your days will be listed here."]


def test_a_notice_that_stays_is_read_out_once_and_only_where_it_can_be_seen(voice: VoiceOver) -> None:
    """While something is wrong, every document says so."""

    trouble, away = Notice(), Notice()
    shown(trouble)
    for _ in range(3):
        trouble.tell("Cortex can’t reach the other Mac.", "Try again")
        away.tell("Nobody has put this anywhere")
    assert voice.heard == ["Cortex can’t reach the other Mac."]
    trouble.clear()
    trouble.tell("Cortex can’t reach the other Mac.", "Try again")
    assert len(voice.heard) == 2, "it is back, and that is news"


def test_nothing_is_prepared_for_nobody(voice: VoiceOver) -> None:
    voice.on = False
    notice = Notice()
    shown(notice)
    notice.tell("Saved.")
    assert voice.heard == []
