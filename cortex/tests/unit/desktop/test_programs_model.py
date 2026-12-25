"""How a browser or an editor stands, and that no more is said than is known."""

from __future__ import annotations

from typing import Any, get_args

import pytest

from cortex.apps.desktop_shell.views.programs.known import KNOWN, Program
from cortex.apps.desktop_shell.views.programs.model import (
    ABOUT,
    NOT_YET,
    WORKS_WITH,
    Found,
    Heard,
    Standing,
    about,
    first_line,
    if_that_fails,
    steps,
    to_update,
    who_is_heard,
)
from cortex.libs.schemas import realtime
from cortex.libs.schemas.ws_message import Identify
from cortex.scripts.desktop_scenes.programs import talking

PROGRAMS = {program.id: program for program in KNOWN}
CHROME, CURSOR = PROGRAMS["chrome"], PROGRAMS["cursor"]
NOT_THERE, SET_UP, LOST = Found(False), Found(True), Found(True, reaches=False)
OFF, OLD = Found(True, enabled=False), Found(True, old=True)


def standing(program: Program = CHROME, found: Found | None = NOT_THERE, **more: Any) -> Standing:
    return Standing(program, found, **more)


@pytest.mark.parametrize(("known", "phase", "act"), [
    ({"found": None}, "looking", ""),
    ({}, "apart", "Connect"),
    ({"doing": True}, "doing", "Connecting…"),
    ({"handed_over": True, "page_open": True}, "yours", ""),
    ({"handed_over": True, "found": LOST}, "lost", "Connect again"),
    ({"found": SET_UP}, "set up", "Connect again"),
    ({"found": LOST}, "lost", "Connect again"),
    ({"found": OFF}, "off", "Open chrome://extensions"),
    ({"found": OFF, "handed_over": True}, "off", "Open chrome://extensions"),
    ({"found": SET_UP, "heard": True}, "connected", ""),
    ({"heard": True}, "connected", ""),
    ({"heard": True, "doing": True, "trouble": "It broke."}, "connected", ""),
    ({"trouble": "It broke."}, "apart", "Try again"),
    ({"trouble": "It broke.", "doing": True}, "doing", "Connecting…"),
    ({"found": OLD}, "old", "Update"),
    ({"found": OLD, "doing": True}, "doing", "Updating…"),
    ({"found": OLD, "heard": True}, "connected", "Update"),
    ({"found": OLD, "heard": True, "doing": True}, "doing", "Updating…"),
    ({"found": OLD, "heard": True, "trouble": "It broke."}, "connected", "Try again"),
    ({"found": OLD, "can_connect": False}, "old", ""),
])
def test_how_it_stands_and_what_there_is_to_press(known: dict[str, Any], phase: str, act: str) -> None:
    one = standing(**known)
    assert (one.phase, one.act) == (phase, act)


def test_connected_is_said_only_of_one_that_talks_to_cortex_now() -> None:
    for found in (None, NOT_THERE, SET_UP, LOST):
        for handed_over in (False, True):
            one = standing(found=found, handed_over=handed_over, page_open=True)
            assert one.line != "Connected." and "connected." not in first_line([one]).removeprefix("Nothing is connected")
    assert standing(heard=True).line == "Connected."


def test_why_it_did_not_work_stands_there_until_somebody_tries_again() -> None:
    failed = standing(trouble="Chrome could not be told where Cortex is.")
    assert failed.line == "Chrome could not be told where Cortex is."
    assert standing(trouble="It broke.", doing=True).line == "One moment."
    assert standing(trouble="It broke.", heard=True).line == "Connected."


def test_it_says_how_much_is_left() -> None:
    long, half_way = (standing(found=found, handed_over=True, page_open=True) for found in (NOT_THERE, SET_UP))
    assert long.line.startswith("The rest is yours, in Chrome. No store has the extension yet")
    for there in (half_way, standing(found=SET_UP, handed_over=True)):
        assert there.line == "One step is left. This page goes on by itself."


def test_one_that_was_switched_off_says_so_and_does_not_send_anybody_in_circles() -> None:
    """Connecting it again, or starting the browser again, would change nothing."""

    off = standing(found=OFF)
    assert off.line == "Switched off in Chrome."
    assert steps(standing(found=OFF, handed_over=True, page_open=True)) == ()


def test_from_a_place_where_nothing_can_find_cortex_nothing_is_offered() -> None:
    for found in (NOT_THERE, SET_UP, LOST, OFF):
        for trouble in ("", "It broke."):
            assert standing(found=found, trouble=trouble, can_connect=False).act == ""
    assert standing(can_connect=False).line == "Not connected."
    assert standing(can_connect=False, heard=True).line == "Connected."


def test_an_editor_keeps_the_extension_it_has_and_its_row_says_so() -> None:
    """The app cannot put another one in its place by itself, as it does for a browser. And to load
    the window anew would only begin the old one once more."""

    old = standing(CURSOR, OLD)
    assert old.line == "Its extension is from an earlier Cortex."
    assert standing(CURSOR, OLD, heard=True).line == "Connected. Its extension is from an earlier Cortex."
    assert standing(CURSOR, OLD, heard=True, trouble="It broke.").line == "It broke."
    assert "“Reload Window”" in standing(CURSOR, SET_UP).line, "and after that it helps"
    new = standing(CURSOR, SET_UP, heard=True, handed_over=True)
    assert (new.line, new.act) == (
        "Connected. The new extension begins once you press Shift-Command-P there and choose"
        " “Reload Window”.", "",
    )


def test_who_still_has_an_old_one_is_said_by_name() -> None:
    code, chrome = standing(PROGRAMS["vscode"], OLD), standing(found=SET_UP)
    assert to_update([chrome, standing(CURSOR, SET_UP)]) == ""
    assert to_update([chrome, code]) == "VS Code needs the new extension." == first_line([chrome, code])
    both = [chrome, code, standing(CURSOR, OLD, heard=True)]
    assert to_update(both) == "VS Code and Cursor need the new extension."
    assert first_line(both) == to_update(both), "what does not work goes before what does"
    assert to_update([standing(CURSOR, OLD, doing=True)]) == "Cursor needs the new extension.", "until it is done"


def test_what_is_set_up_says_how_to_wake_it() -> None:
    """A browser reads the way to Cortex once, as it starts. Closing its windows does not end it."""

    assert "quit it with Command-Q and open it again" in standing(found=SET_UP).line
    assert "“Reload Window”" in standing(CURSOR, SET_UP).line


# -- what is left to do -----------------------------------------------------


def marks(one: Standing) -> list[bool]:
    return [step.done for step in steps(one)]


def test_a_browser_is_walked_through_what_only_its_owner_can_do() -> None:
    left = standing(handed_over=True, page_open=True)
    assert [step.text for step in steps(left)] == [
        "Switch on “Developer mode”", "Press “Load unpacked”",
        "Press Shift-Command-G, Command-V, and Return twice",
        "Quit Chrome with Command-Q, and open it again",
    ]
    assert marks(left) == [False, False, False, False]


def test_the_steps_are_done_as_soon_as_the_extension_is_there() -> None:
    assert marks(standing(found=SET_UP, handed_over=True, page_open=True)) == [True, True, True, False]


def test_a_page_that_did_not_open_is_a_step_of_its_own() -> None:
    texts = [step.text for step in steps(standing(handed_over=True, page_open=False))]
    assert texts[0] == "Open chrome://extensions in Chrome" and len(texts) == 5


def test_one_that_had_the_extension_has_to_be_started_again_and_no_more() -> None:
    """Loading it a second time would leave two of them."""

    short = standing(found=SET_UP, handed_over=True)
    assert [step.text for step in steps(short)] == ["Quit Chrome with Command-Q, and open it again"]
    assert if_that_fails(short) == (
        "If that does not help, remove Cortex at chrome://extensions, come back, and connect it anew."
    )


def test_if_it_is_taken_away_then_it_can_be_connected_anew() -> None:
    assert standing(handed_over=True).act == "Connect"


def test_there_are_steps_only_after_somebody_has_pressed_connect() -> None:
    for one in (
        standing(), standing(found=SET_UP), standing(doing=True), standing(found=LOST),
        standing(handed_over=True, page_open=True, heard=True),
    ):
        assert steps(one) == () and if_that_fails(one) == ""
    assert if_that_fails(standing(handed_over=True, page_open=True)) == ""


# -- all of them together ---------------------------------------------------


def test_the_first_line_answers_whether_anything_is_connected() -> None:
    chrome, cursor = standing(heard=True), standing(CURSOR, heard=True)
    assert first_line([chrome, standing(CURSOR)]) == "Chrome is connected."
    assert first_line([chrome, cursor]) == "Chrome and Cursor are connected."
    assert first_line([standing(), standing(CURSOR)]) == "Nothing is connected yet."
    assert first_line([standing(found=SET_UP)]) == "Nothing is connected right now."
    assert first_line([standing(found=None)]) == "Nothing is connected yet."
    assert first_line([]) == "Nothing here to connect."


def test_what_does_not_work_any_more_goes_before_what_is_well() -> None:
    """Somebody comes to this page because something is wrong, and reads that all is well."""

    code, lost = standing(PROGRAMS["vscode"], heard=True), standing(found=LOST)
    assert first_line([lost, code]) == first_line([lost, code], ["Windsurf"]) == "Chrome can’t find Cortex."
    assert first_line([standing(found=LOST, doing=True), code]) == "VS Code is connected.", "it is being seen to"
    # They have done that themselves, and may want it like that.
    assert first_line([standing(found=OFF), code]) == "VS Code is connected."


def test_an_extension_belongs_to_the_program_that_it_says_it_is_in() -> None:
    """A browser comes as the one that it is. An editor says its name, and all of them may be here."""

    here = [standing(program, SET_UP) for program in KNOWN]
    assert who_is_heard(here, talking("edge", "cursor")) == Heard(frozenset({"edge", "cursor"}))
    assert who_is_heard(here, talking("vscode")) == Heard(frozenset({"vscode"}))
    assert who_is_heard(here, talking(*PROGRAMS)) == Heard(frozenset(PROGRAMS))
    assert who_is_heard(here, talking()) == Heard()
    unseen = [standing(PROGRAMS["vscode"], None), standing(CURSOR)]
    assert who_is_heard(unseen, talking("vscode")).here == {"vscode"}, "nobody has to look into its folders for that"


def test_whoever_is_none_of_these_is_connected_all_the_same() -> None:
    """A browser may be built on Chrome, and an editor may be one that Cortex does not know, or
    lie where nobody finds it."""

    code = [standing(PROGRAMS["vscode"], SET_UP)]
    assert who_is_heard(code, talking("chrome")).others == ("a browser",)
    assert who_is_heard(code, talking("Windsurf", "cursor")).others == ("Windsurf", "Cursor")
    assert who_is_heard([], talking("chrome", "edge", "insiders")).others == ("a browser", "VS Code Insiders")
    nameless = realtime.Connected(programs=[realtime.Program(kind="vscode")])
    assert who_is_heard(code, nameless) == Heard(others=("an editor",)), "it does not say which"
    named = realtime.Connected(programs=[realtime.Program(kind="chrome", name="Brave Browser")])
    assert who_is_heard([standing()], named) == Heard(others=("Brave Browser",))


def test_the_first_line_names_them_as_far_as_they_have_a_name() -> None:
    code = standing(PROGRAMS["vscode"])
    assert first_line([code], ["a browser"]) == "A browser is connected."
    assert first_line([], ["an editor"]) == "An editor is connected."
    assert first_line([standing(heard=True), code], ["Windsurf"]) == "Chrome and Windsurf are connected."
    assert about([], ["a browser"]) == about([standing(heard=True), code]) == ABOUT
    assert about([]) == WORKS_WITH


def test_as_long_as_nothing_was_ever_connected_it_says_what_there_is_without_it() -> None:
    code = PROGRAMS["vscode"]
    never, closed = standing(code), standing(code, found=Found(extension=True))
    assert (first_line([never]), about([never])) == ("Nothing is connected yet.", NOT_YET)
    assert (first_line([closed]), about([closed])) == ("Nothing is connected right now.", ABOUT)
    assert all(text.endswith("draws your day, and all it offers is a break.") for text in (NOT_YET, WORKS_WITH))


def test_everything_that_connecting_needs_is_known_of_each() -> None:
    assert len(PROGRAMS) == len(KNOWN) == len({program.maker_calls_it for program in KNOWN})
    kinds = get_args(Identify.model_fields["client_type"].annotation)
    assert {program.speaks_as for program in KNOWN} == set(kinds) - {"desktop"}
    assert set(get_args(realtime.Program.model_fields["kind"].annotation)) == set(kinds) - {"desktop"}
    assert len({program.full_name for program in KNOWN}) == len(KNOWN)
    for program in KNOWN:
        if program.kind == "browser":
            assert program.page.endswith("://extensions") and program.switch_at
        else:
            assert program.keeps.startswith(".") and program.tool
    for name in ("Chrome", "Edge", "VS Code", "Cursor", "VSCodium"):
        assert name in WORKS_WITH
    assert "once you agree" in ABOUT
