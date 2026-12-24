"""What a window tells Cortex to let go to Claude: which kinds of things, and a note."""

from __future__ import annotations

from cortex.apps.desktop_shell.views.claude.what_goes import KINDS, LONGEST_NOTE, NOTE, Choice
from cortex.libs.schemas.privacy import ContextSourceSelection, CurrentContextPreviewRequest


def test_nothing_may_go_until_somebody_chooses_it() -> None:
    for nothing in (Choice(), Choice(note="  \n")):
        letter = nothing.letter()
        assert not any(letter["selection"].values()) and letter["extra_context"] == ""
        assert set(letter["selection"]) == set(ContextSourceSelection.model_fields)


def test_the_window_sends_which_kinds_and_the_note_and_nothing_it_has_seen() -> None:
    letter = Choice(frozenset({"editor_content"}), f"  why? {'x' * 3000}").letter()
    assert set(letter) == {"selection", "extra_context"}
    assert {name for name, on in letter["selection"].items() if on} == {"editor_content", NOTE}
    assert all(isinstance(on, bool) for on in letter["selection"].values())
    assert letter["extra_context"].startswith("why?") and len(letter["extra_context"]) == LONGEST_NOTE
    CurrentContextPreviewRequest.model_validate(letter)


def test_a_kind_that_this_window_does_not_know_is_not_let_through() -> None:
    """A newer Cortex may have kept one that nobody has read about here."""

    letter = Choice(frozenset({"something_newer", KINDS[0].id})).letter()
    assert {name for name, on in letter["selection"].items() if on} == {KINDS[0].id}
