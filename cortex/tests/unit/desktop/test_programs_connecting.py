"""Connecting a browser or an editor: no window waits, and nothing old overtakes something new."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import Found, Standing
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED, CannotConnect, Installed
from cortex.scripts.desktop_scenes.programs import (
    LOST,
    NOT_THERE,
    OFF,
    OLD,
    SET_UP,
    AtOnce,
    OneMac,
    talking,
)
from cortex.tests.support.desktop import until


class Later(Errands):
    """Somebody is sent off, and comes back when the test says so."""

    def __init__(self) -> None:
        super().__init__()
        self.out: list[tuple[Callable[[], Any], Callable[[Any], None], Callable[[Exception], None]]] = []

    def run(self, asker: Any, work: Any, then: Any, failed: Any) -> None:
        self.out.append((work, then, failed))

    def come_back(self, which: int = 0) -> None:
        work, then, failed = self.out.pop(which)
        try:
            found = work()
        except Exception as error:
            failed(error)
        else:
            then(found)


class Counting(OneMac):
    """Writes down what it is asked, and on which thread."""

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self.asked: list[str] = []
        self.threads: set[int] = set()

    def _note(self, what: str) -> None:
        self.asked.append(what)
        self.threads.add(threading.get_ident())

    def installed(self) -> Any:
        self._note("installed")
        return super().installed()

    def look(self, one: Installed) -> Found:
        self._note(f"look {one.program.id}")
        return super().look(one)

    def glance(self, one: Installed) -> Found:
        self._note(f"glance {one.program.id}")
        return super().glance(one)

    def connect(self, one: Installed) -> Path | None:
        self._note(f"connect {one.program.id}")
        return super().connect(one)

    def open_page(self, one: Installed) -> bool:
        self._note(f"page {one.program.id}")
        return super().open_page(one)


def programs(
    mac: OneMac, errands: Errands | None = None, *, look: bool = True
) -> tuple[Programs, list[str]]:
    copied: list[str] = []
    made = Programs(mac, copied.append, errands=errands or AtOnce())
    if look:
        made.look()
    return made, copied


def of(made: Programs, name: str) -> Standing:
    [found] = [one for one in made.standings if one.program.id == name]
    return found


# -- looking ----------------------------------------------------------------


def test_nobody_looks_before_somebody_comes() -> None:
    mac = Counting({"chrome": SET_UP})
    made, _ = programs(mac, look=False)
    assert mac.asked == [] and made.standings == () and not made.looked


def test_the_window_never_waits_for_an_answer() -> None:
    """A browser's helper is started to find out, and an editor's tool takes seconds."""

    mac = Counting({"chrome": NOT_THERE, "vscode": NOT_THERE})
    made, copied = programs(mac, Errands())
    assert made.standings == ()
    until(lambda: len(made.standings) == 2 and all(one.phase == "apart" for one in made.standings))
    made.connect_to("vscode")
    assert of(made, "vscode").phase == "doing"
    until(lambda: of(made, "vscode").phase == "set up")
    made.connect_to("chrome")
    until(lambda: of(made, "chrome").phase == "yours")
    made.look_for_extensions()
    until(lambda: "glance chrome" in mac.asked)
    assert {"installed", "look chrome", "connect vscode", "connect chrome", "page chrome"} <= set(mac.asked)
    assert threading.get_ident() not in mac.threads
    assert len(copied) == 1


def test_until_somebody_has_looked_nothing_is_said_about_any_of_them() -> None:
    later = Later()
    made, _ = programs(OneMac({"chrome": SET_UP}), later)
    assert not made.looked
    later.come_back()
    assert made.looked and of(made, "chrome").phase == "looking" and of(made, "chrome").line == ""
    later.come_back()
    assert of(made, "chrome").phase == "set up"


def test_one_that_was_taken_away_is_gone_and_the_others_stay_as_they_were() -> None:
    mac = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE})
    made, _ = programs(mac)
    made.connect_to("chrome")
    del mac.found["vscode"]
    made.look()
    assert [one.program.id for one in made.standings] == ["chrome"]
    assert of(made, "chrome").phase == "yours", "somebody is in the middle of it"


def test_one_question_at_a_time_about_each_of_them() -> None:
    later = Later()
    made, _ = programs(OneMac({"chrome": NOT_THERE}), later)
    later.come_back()
    made.look()
    later.come_back(1)
    assert len(later.out) == 1, "the first question about it is still out"
    later.come_back()
    made.look()
    later.come_back()
    assert len(later.out) == 1


def test_a_look_that_cannot_be_taken_is_no_reason_to_offer_nothing() -> None:
    class Blind(OneMac):
        def look(self, one: Installed) -> Found:
            raise OSError("Preferences cannot be read")

    made, _ = programs(Blind({"chrome": SET_UP}))
    assert of(made, "chrome").act == "Connect"
    made.hear(talking("chrome"))
    made.look()
    assert of(made, "chrome").phase == "connected"


def test_if_nobody_can_say_what_is_here_that_is_known_too() -> None:
    class Closed(OneMac):
        def installed(self) -> Any:
            raise PermissionError("/Applications")

    heard: list[bool] = []
    made, _ = programs(Closed({}), look=False)
    made.changed.connect(lambda: heard.append(made.looked))
    made.look()
    assert heard == [True] and made.standings == ()


# -- connecting -------------------------------------------------------------


def test_a_browser_gets_all_that_cortex_can_do_and_its_owner_the_rest() -> None:
    mac = Counting({"edge": NOT_THERE})
    made, copied = programs(mac)
    made.connect_to("edge")
    assert mac.asked[-2:] == ["connect edge", "page edge"]
    assert copied == ["/Applications/Cortex.app/Contents/Resources/browser_extension_edge"]
    assert of(made, "edge").phase == "yours" and of(made, "edge").page_open is True
    made.show_page("edge")
    assert mac.asked[-1] == "page edge" and len(copied) == 2, "the clipboard may hold something else by now"


@pytest.mark.parametrize("opens", [False, None])
def test_a_page_that_does_not_open_is_named_in_the_steps(opens: bool | None) -> None:
    class Shut(OneMac):
        def open_page(self, one: Installed) -> bool:
            if opens is None:
                raise OSError("no such application")
            return opens

    made, copied = programs(Shut({"chrome": NOT_THERE}))
    made.connect_to("chrome")
    assert of(made, "chrome").phase == "yours" and of(made, "chrome").page_open is False
    assert len(copied) == 1


def test_an_editor_is_set_up_without_anybody() -> None:
    mac = Counting({"cursor": NOT_THERE})
    made, copied = programs(mac)
    made.connect_to("cursor")
    assert of(made, "cursor").phase == "set up" and copied == []
    assert "page cursor" not in mac.asked


@pytest.mark.parametrize("found", [SET_UP, LOST])
def test_a_browser_that_has_the_extension_gets_no_second_one(found: Found) -> None:
    mac = Counting({"chrome": found})
    made, copied = programs(mac)
    made.connect_to("chrome")
    chrome = of(made, "chrome")
    assert chrome.phase == "yours" and chrome.page_open is None
    assert copied == [] and "page chrome" not in mac.asked


def test_one_that_is_broken_can_be_removed_and_connected_anew() -> None:
    mac = Counting({"chrome": SET_UP})
    made, copied = programs(mac)
    made.connect_to("chrome")
    made.show_page("chrome")
    assert mac.asked[-1] == "page chrome" and copied == [], "nothing is to be pasted there"
    assert of(made, "chrome").page_open is None and of(made, "chrome").phase == "yours"
    mac.found["chrome"] = NOT_THERE
    made.look_for_extensions()
    assert of(made, "chrome").act == "Connect"
    made.connect_to("chrome")
    assert of(made, "chrome").page_open is True and len(copied) == 1


def test_the_steps_go_on_by_themselves_when_the_extension_is_there() -> None:
    mac = Counting({"chrome": NOT_THERE, "vscode": NOT_THERE})
    made, _ = programs(mac)
    made.look_for_extensions()
    assert "glance chrome" not in mac.asked, "nobody is at it"
    made.connect_to("chrome")
    mac.found["chrome"] = SET_UP
    made.look_for_extensions()
    assert of(made, "chrome").found == SET_UP and of(made, "chrome").phase == "yours"
    made.hear(talking("chrome"))
    assert of(made, "chrome").phase == "connected"
    before = len(mac.asked)
    made.look_for_extensions()
    assert len(mac.asked) == before, "there is nothing left to see"


def test_a_look_that_shows_nothing_new_is_no_news() -> None:
    """While somebody is at the steps it happens every other second."""

    made, _ = programs(OneMac({"chrome": NOT_THERE}))
    made.connect_to("chrome")
    told: list[int] = []
    made.changed.connect(lambda: told.append(1))
    made.look_for_extensions()
    assert told == []


def test_connecting_does_not_have_to_wait_for_the_first_look() -> None:
    """The first run offers it as soon as the browser is found."""

    later, mac = Later(), Counting({"chrome": NOT_THERE})
    made, copied = programs(mac, later)
    later.come_back()
    assert of(made, "chrome").phase == "looking"
    made.connect_to("chrome")
    later.come_back(1)
    later.come_back(1)
    assert of(made, "chrome").phase == "yours" and of(made, "chrome").page_open and len(copied) == 1
    later.come_back()
    assert of(made, "chrome").phase == "yours", "the look from before the press is an old one"


def test_a_second_press_changes_nothing() -> None:
    later, mac = Later(), Counting({"vscode": NOT_THERE})
    made, _ = programs(mac, later)
    later.come_back()
    later.come_back()
    made.connect_to("vscode")
    made.connect_to("vscode")
    assert len(later.out) == 1
    later.come_back()
    assert mac.asked.count("connect vscode") == 1


def test_a_look_from_before_the_press_does_not_undo_what_came_of_it() -> None:
    later, mac = Later(), OneMac({"vscode": NOT_THERE})
    made, _ = programs(mac, later)
    later.come_back()
    [(_, saw_nothing, _)] = later.out
    made.connect_to("vscode")
    later.come_back(1)
    assert of(made, "vscode").phase == "set up"
    saw_nothing(NOT_THERE)
    assert of(made, "vscode").phase == "set up"


def test_nobody_looks_at_one_that_is_being_connected() -> None:
    """What there is to see now is half of it."""

    later, mac = Later(), Counting({"chrome": NOT_THERE, "vscode": NOT_THERE})
    made, _ = programs(mac, later)
    for _ in range(3):
        later.come_back()
    made.connect_to("vscode")
    made.look()
    later.come_back(1)
    later.come_back(1)
    assert mac.asked.count("look chrome") == 2 and mac.asked.count("look vscode") == 1
    later.come_back()
    assert later.out == [] and of(made, "vscode").phase == "set up"


def test_whoever_comes_back_in_the_middle_of_the_steps_keeps_them() -> None:
    """To try out the helper each time would only give it the chance to fail once."""

    mac = Counting({"chrome": NOT_THERE})
    made, _ = programs(mac)
    made.connect_to("chrome")
    mac.found["chrome"], before = LOST, len(mac.asked)
    made.look()
    assert mac.asked[before:] == ["installed", "glance chrome"]
    assert of(made, "chrome").phase == "yours" and of(made, "chrome").line.startswith("One step is left.")


def test_an_old_extension_is_replaced_with_one_press() -> None:
    mac = Counting({"vscode": OLD})
    made, _ = programs(mac)
    assert (of(made, "vscode").phase, of(made, "vscode").act) == ("old", "Update")
    made.connect_to("vscode")
    assert mac.asked.count("connect vscode") == 1
    assert of(made, "vscode").phase == "set up" and "“Reload Window”" in of(made, "vscode").line


def test_one_that_talks_all_the_same_is_old_until_it_is_replaced_and_new_once_it_begins() -> None:
    """After a small update both may understand each other. Whoever is connected still has an old one
    then, and the new one begins only when they load the window anew."""

    made, _ = programs(OneMac({"vscode": OLD}))
    made.hear(talking("vscode"))
    assert of(made, "vscode").line == "Connected. Its extension is from an earlier Cortex."
    made.look()
    made.connect_to("vscode")
    assert of(made, "vscode").line.startswith("Connected. The new extension begins once")
    made.hear(talking())
    assert of(made, "vscode").phase == "set up"
    made.hear(talking("vscode"))
    assert (of(made, "vscode").line, of(made, "vscode").act) == ("Connected.", "")


def test_whoever_was_connected_before_an_update_still_is_and_is_asked_nothing() -> None:
    """What the page says by then may be from before the browser was told anew."""

    class Moved(Counting):
        def renew(self) -> bool:
            self._note("renew")
            self.found["chrome"], before = SET_UP, self.found["chrome"]
            return before == LOST

    mac = Moved({"chrome": LOST})
    made, _ = programs(mac, look=False)
    made.renew()
    assert mac.asked == ["renew"], "nobody looks before somebody comes"
    mac.found["chrome"] = LOST
    made.look()
    assert of(made, "chrome").phase == "lost"
    made.renew()
    assert of(made, "chrome").phase == "set up"


def test_a_browser_that_cannot_be_told_anew_keeps_nobody_from_anything(
    caplog: pytest.LogCaptureFixture
) -> None:
    class Broken(OneMac):
        def renew(self) -> bool:
            raise RuntimeError("the native host cannot be started")

    made, _ = programs(Broken({"chrome": SET_UP}))
    made.renew()
    assert of(made, "chrome").phase == "set up" and "was not told anew" in caplog.text


def test_what_went_wrong_is_said_and_can_be_tried_again() -> None:
    mac = OneMac({"vscode": NOT_THERE}, refuses="VS Code did not finish within a minute.")
    made, _ = programs(mac)
    made.connect_to("vscode")
    assert of(made, "vscode").line == "VS Code did not finish within a minute."
    assert of(made, "vscode").act == "Try again"
    mac.refuses = ""
    made.connect_to("vscode")
    assert of(made, "vscode").phase == "set up" and of(made, "vscode").trouble == ""


def test_an_error_that_nobody_expected_does_not_reach_the_page(caplog: pytest.LogCaptureFixture) -> None:
    class Broken(OneMac):
        def connect(self, one: Installed) -> Path | None:
            raise KeyError("target_browsers")

    made, _ = programs(Broken({"chrome": NOT_THERE}))
    made.connect_to("chrome")
    assert of(made, "chrome").line == "Something went wrong here, and nothing is connected. Try once more."
    assert "target_browsers" in caplog.text, "it is written down for whoever looks into it"
    assert not issubclass(KeyError, CannotConnect)


def test_nothing_happens_to_a_program_that_is_not_here() -> None:
    made, copied = programs(OneMac({"chrome": NOT_THERE}))
    made.connect_to("edge")
    made.show_page("edge")
    made.show_page("chrome")
    assert copied == [] and of(made, "chrome").phase == "apart"


# -- who talks to Cortex ----------------------------------------------------


def test_whoever_is_heard_is_connected_and_whoever_leaves_is_not() -> None:
    made, _ = programs(OneMac({"chrome": SET_UP, "vscode": SET_UP}))
    told: list[list[str]] = []
    made.changed.connect(lambda: told.append([one.phase for one in made.standings]))
    made.hear(talking("chrome"))
    made.hear(talking("chrome"))
    made.hear(talking())
    assert told == [["connected", "set up"], ["set up", "set up"]], "the same again is no news"


def test_what_a_look_shows_of_one_that_is_connected_is_not_forgotten() -> None:
    """It talks to Cortex now, and at its next start it will not find it any more."""

    mac = OneMac({"chrome": SET_UP})
    made, _ = programs(mac)
    made.hear(talking("chrome"))
    mac.found["chrome"] = LOST
    made.look()
    assert of(made, "chrome").phase == "connected"
    made.hear(talking())
    assert of(made, "chrome").phase == "lost"


def test_a_look_at_one_that_is_gone_meanwhile_brings_nothing_back() -> None:
    later, mac = Later(), OneMac({"chrome": SET_UP, "vscode": SET_UP})
    made, _ = programs(mac, later)
    later.come_back()
    del mac.found["vscode"]
    [_, (_, saw, _)] = later.out
    made.look()
    later.come_back(2)
    saw(SET_UP)
    assert [one.program.id for one in made.standings] == ["chrome"]


def test_whoever_was_heard_has_no_trouble_and_has_the_extension() -> None:
    """Also if it spoke before anybody had looked into its folders again."""

    mac = OneMac({"chrome": NOT_THERE, "edge": NOT_THERE}, refuses="It broke.")
    made, _ = programs(mac)
    made.connect_to("chrome")
    mac.refuses = ""
    made.connect_to("edge")
    made.hear(talking("chrome", "edge"))
    made.hear(talking())
    assert of(made, "chrome").trouble == ""
    assert [one.phase for one in made.standings] == ["set up", "set up"]


def test_of_two_editors_the_one_that_speaks_is_the_connected_one() -> None:
    made, _ = programs(OneMac({"vscode": SET_UP, "cursor": SET_UP}))
    made.hear(talking("cursor"))
    assert [(one.program.id, one.phase) for one in made.standings] == [("vscode", "set up"), ("cursor", "connected")]


def test_what_was_heard_before_anybody_looked_is_not_forgotten() -> None:
    later = Later()
    made, _ = programs(OneMac({"chrome": SET_UP}), later, look=False)
    made.hear(talking("chrome"))
    made.look()
    later.come_back()
    assert of(made, "chrome").phase == "connected", "nobody has to look into its folders for that"


def test_whoever_is_none_of_these_is_heard_too() -> None:
    made, _ = programs(OneMac({"vscode": NOT_THERE}))
    told: list[tuple[str, ...]] = []
    made.changed.connect(lambda: told.append(made.others))
    made.hear(talking("chrome"))
    made.hear(talking("chrome"))
    made.hear(talking("chrome", "Windsurf"))
    made.hear(talking())
    assert told == [("a browser",), ("a browser", "Windsurf"), ()], "the same again is no news"


# -- where this copy lies ---------------------------------------------------


def test_from_a_place_where_nothing_can_find_it_nothing_is_even_tried() -> None:
    mac = Counting({"chrome": NOT_THERE, "vscode": SET_UP}, misplaced=MISPLACED)
    made, _ = programs(mac)
    assert made.misplaced == MISPLACED and [one.act for one in made.standings] == ["", ""]
    for name in ("chrome", "vscode"):
        made.connect_to(name)
    assert not {"connect chrome", "connect vscode"} & set(mac.asked)
    mac.misplaced = ""
    made.look()
    assert not made.misplaced and [one.act for one in made.standings] == ["Connect", "Connect again"]


# -- one that was switched off ----------------------------------------------


def test_one_that_is_switched_off_is_switched_on_where_that_can_be_done() -> None:
    mac = Counting({"chrome": OFF})
    made, copied = programs(mac)
    made.connect_to("chrome")
    assert "connect chrome" not in mac.asked and mac.asked[-1] == "page chrome" and copied == []
    assert of(made, "chrome").phase == "off", "it is not switched on by looking at the page"
    mac.found["chrome"] = SET_UP
    made.look()
    assert of(made, "chrome").phase == "set up"


def test_one_that_is_switched_off_in_the_middle_of_it_says_so() -> None:
    mac = OneMac({"chrome": SET_UP})
    made, _ = programs(mac)
    made.connect_to("chrome")
    assert of(made, "chrome").phase == "yours"
    mac.found["chrome"] = OFF
    made.look()
    assert of(made, "chrome").phase == "off"
