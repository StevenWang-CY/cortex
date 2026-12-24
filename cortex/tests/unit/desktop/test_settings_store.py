"""A setting counts at once, waits if nobody listens, and goes back if it cannot hold."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import fields
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.settings.chosen import same
from cortex.apps.desktop_shell.views.settings.older import OLDER, older_choices
from cortex.apps.desktop_shell.views.settings.speaking import MOST
from cortex.apps.desktop_shell.views.settings.store import (
    NOT_KEPT,
    NOT_TAKEN,
    Chosen,
    Store,
    as_said,
)
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas import settings as contract
from cortex.scripts.desktop_scenes import STOPPED
from cortex.services.keeping.settings import Settings
from cortex.tests.support.shelf import Shelf


class Cortex:
    """The other side: it hears letters, and answers when the test says so."""

    def __init__(self, kept: dict[str, Any] | None = None) -> None:
        self.heard: list[dict[str, Any]] = []
        self.time = 100.0
        self.told = 0
        self.writes = True
        self.store = Store(kept, self.heard.append, clock=lambda: self.time, written=lambda: self.writes)
        self.store.listen(self._count)

    def _count(self) -> None:
        self.told += 1

    def says(self, refused: dict[str, str] | None = None, **settings: Any) -> None:
        self.store.hear({"settings": settings, "refused": refused or {}, "troubles": {}})


def test_before_anybody_has_said_anything_it_is_as_in_a_new_cortex() -> None:
    store = Cortex().store
    assert store.now == Chosen()
    assert store.running is None and store.away is None and not store.troubles


def test_a_change_counts_at_once_and_cortex_hears_only_that() -> None:
    cortex = Cortex()
    cortex.says(suggestions=True, look_if_there=False)
    cortex.store.change("look_if_there", True)
    assert cortex.store.now.look_if_there and cortex.store.now.suggestions
    assert cortex.heard == [{"change": {"look_if_there": True}}]
    cortex.says(suggestions=True, look_if_there=True)
    assert cortex.store.now.look_if_there and len(cortex.heard) == 1


def test_what_is_so_already_is_not_said_again() -> None:
    cortex = Cortex()
    cortex.says(suggestions_an_hour=4)
    cortex.store.change("suggestions_an_hour", 4)
    assert not cortex.heard


def test_there_is_no_setting_that_cortex_does_not_have() -> None:
    with pytest.raises(ValueError, match="sensitivity"):
        Store().change("sensitivity", 3)


# -- the same words on both sides -------------------------------------------


COMING: dict[str, Any] = {"reasons_off": ()}
"""Decided for both sides. Once the contract has it, what stands there counts, and this can go."""


def test_every_setting_here_is_one_of_the_contract_and_begins_as_it_does_there() -> None:
    theirs = {**COMING, **contract.Chosen().model_dump()}
    for one in fields(Chosen):
        assert same(getattr(Chosen(), one.name), theirs[one.name]), one.name


OFFERED: list[tuple[str, Any]] = [
    *((name, on) for name in ("suggestions", "look_if_there", "keyboard_and_mouse", "new_tab_page", "verbose") for on in (False, True)),
    *(("suggestions_an_hour", number) for number in (1, 2, 4, MOST)),
    *(("break_after_minutes", minutes) for minutes in (25, 50, 90, 120)),
    ("quiet_hours", {"monday": ((9, 11), (18, 24)), "sunday": ((0, 24),)}), ("quiet_hours", {}),
    ("reasons_off", ("scattered", "adrift")), ("reasons_off", ()),
]


async def test_the_daemon_takes_whatever_the_pages_offer_and_nothing_waits_for_ever() -> None:
    cortex, keeper = Cortex(), Settings(Shelf(), CortexConfig(), lambda names: None)
    cortex.says(**keeper.now.model_dump(mode="json"))
    for name, value in OFFERED:
        if name not in contract.Chosen.model_fields:
            assert name in COMING
            continue
        cortex.heard.clear()
        cortex.store.change(name, value)
        for letter in json.loads(json.dumps(cortex.heard)):
            assert await keeper.change(letter["change"]) == {}, name
        cortex.says(**keeper.now.model_dump(mode="json"))
        assert cortex.store.asked(name) is None and same(cortex.store.value(name), value), name


def test_names_have_no_order() -> None:
    assert same(("adrift", "scattered"), ["scattered", "adrift"]) and not same(("adrift",), ("scattered",))
    assert not same([[18, 24], [9, 11]], [[9, 11], [18, 24]])


def test_what_is_sent_can_be_read_there_and_what_comes_from_there_here() -> None:
    kept: dict[str, Any] = {**AS_ON_A_MAC}
    cortex = Cortex(kept)
    cortex.store.change("look_if_there", True)
    cortex.store.change("break_after_minutes", 90)
    there = contract.SettingsReport(
        execution_mode="authorized", minimum_consent_revision=0, nothing_chosen=True, kinds={},
        settings=contract.Chosen(suggestions_an_hour=3), refused={"look_if_there": "Not now"},
        troubles={"claude": "There is no key"},
    )
    cortex.store.hear(there.model_dump(mode="json"))
    (letter,) = cortex.heard
    act = contract.SettingsAct.model_validate(letter)
    assert act.change == {"break_after_minutes": 90} and act.older == older_choices(AS_ON_A_MAC)
    assert cortex.store.now.suggestions_an_hour == 3
    assert (cortex.store.why_not("look_if_there"), cortex.store.why_not("claude")) == ("Not now", "There is no key")


# -- refused ----------------------------------------------------------------


def test_what_is_refused_goes_back_and_says_why() -> None:
    cortex = Cortex()
    cortex.says(break_after_minutes=50)
    cortex.store.change("break_after_minutes", 5)
    assert cortex.store.now.break_after_minutes == 5
    cortex.says(refused={"break_after_minutes": "Too short"}, break_after_minutes=50)
    assert cortex.store.now.break_after_minutes == 50
    assert cortex.store.why_not("break_after_minutes") == "Too short"
    assert cortex.store.was_refused("break_after_minutes")


def test_the_reason_stays_until_somebody_changes_it_again_or_goes_elsewhere() -> None:
    cortex = Cortex()
    cortex.says(refused={"look_if_there": "No", "suggestions": "No"})
    cortex.says()  # A sensor has begun. That is no answer to what was refused.
    assert cortex.store.why_not("look_if_there") == "No"
    cortex.store.change("look_if_there", True)
    assert cortex.store.why_not("look_if_there") == "" and cortex.store.why_not("suggestions") == "No"
    cortex.store.put_away()
    assert cortex.store.why_not("suggestions") == ""


def test_a_refusal_belongs_to_the_value_that_was_refused() -> None:
    """Somebody has chosen twice, faster than Cortex answers. It answers one letter after the other."""

    cortex = Cortex()
    cortex.says(break_after_minutes=50)
    cortex.store.change("break_after_minutes", 25)
    cortex.store.change("break_after_minutes", 90)
    cortex.says(refused={"break_after_minutes": "Not that"}, break_after_minutes=50)
    assert cortex.store.now.break_after_minutes == 90, "that one has no answer yet"
    assert cortex.store.why_not("break_after_minutes") == ""
    cortex.says(break_after_minutes=90)
    assert cortex.store.now.break_after_minutes == 90 and cortex.store.why_not("break_after_minutes") == ""


def test_of_two_that_are_refused_the_last_is_told() -> None:
    cortex = Cortex()
    cortex.says(break_after_minutes=50)
    cortex.store.change("break_after_minutes", 25)
    cortex.store.change("break_after_minutes", 90)
    cortex.says(break_after_minutes=25)
    cortex.says(refused={"break_after_minutes": "Too long"}, break_after_minutes=25)
    assert cortex.store.now.break_after_minutes == 25
    assert cortex.store.why_not("break_after_minutes") == "Too long"


def test_a_value_that_holds_takes_the_reason_of_an_earlier_one_away() -> None:
    cortex = Cortex()
    cortex.says(break_after_minutes=50)
    cortex.store.change("break_after_minutes", 25)
    cortex.says(refused={"break_after_minutes": "Not that"}, break_after_minutes=50)
    cortex.says(break_after_minutes=50)
    assert cortex.store.why_not("break_after_minutes") == "Not that"
    cortex.says(break_after_minutes=120)  # Chosen elsewhere.
    assert cortex.store.why_not("break_after_minutes") == ""


def test_what_does_not_work_is_no_refusal() -> None:
    cortex = Cortex()
    cortex.store.hear({"settings": {"claude": True}, "troubles": {"claude": "There is no key"}})
    assert cortex.store.now.claude and cortex.store.why_not("claude") == "There is no key"
    assert not cortex.store.was_refused("claude")
    cortex.says(claude=True)
    assert cortex.store.why_not("claude") == ""


@pytest.mark.parametrize(("why", "said"), [
    ("it could not be saved", "It could not be saved."),
    ("There is no key.", "There is no key."),
    ("macOS does not allow it", "macOS does not allow it."),
    ("", ""),
])
def test_a_reason_is_said_as_a_sentence(why: str, said: str) -> None:
    assert as_said(why) == said


# -- answers that come late -------------------------------------------------


def test_an_answer_from_before_the_change_does_not_undo_it() -> None:
    cortex = Cortex()
    cortex.says(suggestions_an_hour=6)
    cortex.store.change("suggestions_an_hour", 4)
    cortex.store.change("suggestions_an_hour", 2)
    cortex.says(suggestions_an_hour=6)
    cortex.says(suggestions_an_hour=4)
    assert cortex.store.now.suggestions_an_hour == 2
    cortex.says(suggestions_an_hour=2)
    cortex.says(suggestions_an_hour=10)  # Now somebody else has changed it.
    assert cortex.store.now.suggestions_an_hour == 10


def test_after_a_while_what_cortex_says_counts_whatever_was_asked() -> None:
    cortex = Cortex()
    cortex.says(look_if_there=False)
    cortex.store.change("look_if_there", True)
    cortex.time += 6
    cortex.says(look_if_there=False)
    assert not cortex.store.now.look_if_there and cortex.store.why_not("look_if_there") == NOT_TAKEN


def test_what_nobody_answers_was_not_taken_and_that_is_said() -> None:
    """A row that has waited long enough says so."""

    cortex = Cortex()
    cortex.says(suggestions=True)
    assert cortex.store.asked("suggestions") is None
    cortex.store.change("suggestions", False)
    first = cortex.store.asked("suggestions")
    cortex.store.change("suggestions", True)
    assert first is not None and cortex.store.asked("suggestions") not in (None, first), "each has its own wait"
    cortex.store.change("suggestions", False)
    cortex.store.give_up("suggestions")
    assert cortex.store.now.suggestions and cortex.store.why_not("suggestions") == NOT_TAKEN
    assert cortex.store.was_refused("suggestions") and cortex.store.asked("suggestions") is None
    cortex.says(suggestions=False)  # It has taken it after all, only late.
    assert not cortex.store.now.suggestions and cortex.store.why_not("suggestions") == ""
    cortex.store.give_up("suggestions")
    assert cortex.store.why_not("suggestions") == "", "there was nothing to give up"


def test_while_cortex_is_not_running_nobody_waits_for_an_answer() -> None:
    cortex = Cortex()
    cortex.says(look_if_there=False)
    cortex.store.lose(STOPPED)
    cortex.store.change("look_if_there", True)
    assert cortex.store.asked("look_if_there") is None
    cortex.store.give_up("look_if_there")
    assert cortex.store.now.look_if_there and cortex.store.why_not("look_if_there") == ""


def test_the_week_is_the_same_whether_it_comes_as_a_list_or_not() -> None:
    cortex = Cortex()
    cortex.says()
    cortex.store.change("quiet_hours", {"monday": ((9, 11), (18, 24))})
    cortex.says(quiet_hours={"monday": [[9, 11], [18, 24]]})
    cortex.says(quiet_hours={})
    assert cortex.store.now.quiet_hours == {}


# -- while nobody listens ---------------------------------------------------


def test_a_change_waits_until_cortex_runs_and_is_said_once() -> None:
    cortex = Cortex()
    cortex.says(look_if_there=False)
    cortex.store.lose(STOPPED)
    assert cortex.store.running is False
    cortex.store.change("break_after_minutes", 90)
    cortex.store.change("break_after_minutes", 25)
    cortex.store.change("look_if_there", True)
    assert cortex.store.now.look_if_there and not cortex.heard
    cortex.time += 3600
    cortex.says(look_if_there=False)
    assert cortex.heard == [{"change": {"look_if_there": True, "break_after_minutes": 25}}], "only the last counts"
    assert cortex.store.now.look_if_there and cortex.store.asked("look_if_there") is not None
    cortex.time += 4
    cortex.says(look_if_there=False)
    assert cortex.store.now.look_if_there, "it was asked for just now, however long it had waited before"
    cortex.says(look_if_there=True, break_after_minutes=25)
    assert len(cortex.heard) == 1 and cortex.store.asked("look_if_there") is None


def test_it_waits_even_through_a_restart_of_the_app() -> None:
    kept: dict[str, Any] = {}
    first = Cortex(kept)
    first.says(suggestions_an_hour=4)
    first.store.lose(STOPPED)
    first.store.change("quiet_hours", {"sunday": ((0, 24),)})
    again = Cortex(json.loads(json.dumps(kept)))
    assert again.store.now.suggestions_an_hour == 4
    assert again.store.now.quiet_hours == {"sunday": [[0, 24]]}
    again.says(suggestions_an_hour=4, quiet_hours={})
    assert again.heard == [{"change": {"quiet_hours": {"sunday": [[0, 24]]}}}]


def test_what_has_to_wait_and_cannot_be_kept_says_so() -> None:
    """The disk is full, or the folder is locked: at the next start of the app it would be gone."""

    cortex = Cortex()
    cortex.says(look_if_there=False)
    cortex.writes = False
    cortex.store.change("look_if_there", True)
    assert cortex.store.why_not("look_if_there") == "", "Cortex keeps it, so nobody needs this copy"
    cortex.says(look_if_there=True)
    cortex.store.lose(STOPPED)
    cortex.store.change("look_if_there", False)
    assert not cortex.store.now.look_if_there and cortex.store.why_not("look_if_there") == NOT_KEPT
    assert cortex.store.was_refused("look_if_there")
    cortex.says(look_if_there=True)
    cortex.says(look_if_there=False)
    assert not cortex.store.now.look_if_there and cortex.store.why_not("look_if_there") == ""


@pytest.mark.parametrize("rubbish", ["", "[", "[]", '"x"', "7", '{"holds": 3}', None, 12])
def test_what_somebody_else_has_written_there_does_no_harm(rubbish: object) -> None:
    assert Store({"settings": rubbish}).now == Chosen()


@pytest.mark.parametrize(("name", "noted", "fits"), [
    ("suggestions_an_hour", "six", False), ("suggestions_an_hour", None, True), ("suggestions_an_hour", 4, True),
    ("break_after_minutes", None, False), ("break_after_minutes", True, False), ("look_if_there", 1, False),
    ("look_if_there", True, True), ("new_tab_page", None, True), ("new_tab_page", "yes", False),
    ("quiet_hours", 3, False), ("quiet_hours", {"monday": [[9, 11]]}, True), ("reasons_off", ["adrift"], True),
    ("reasons_off", "adrift", False), ("dollars_a_day", 2, True), ("claude_through", 7, False),
    ("break_after_minutes", 50.5, False), ("break_after_minutes", 1e9, False), ("dollars_a_day", -1, False),
    ("claude_through", "nowhere", False), ("reasons_off", ["adrift", 7], False), ("look_if_there", "yes", False),
    ("quiet_hours", {"someday": [[9, 11]]}, False), ("quiet_hours", {"monday": [[9, 11], "x"]}, False),
])
def test_only_what_can_be_a_setting_is_taken_from_there(name: str, noted: object, fits: bool) -> None:
    """The daemon knows what can be one, and is asked."""

    for part in ("holds", "waiting"):
        store = Store({"settings": json.dumps({part: {name: noted}})})
        assert store.value(name) == (noted if fits else getattr(Chosen(), name))


def test_whole_minutes_stay_whole() -> None:
    """Another program may write 50.0 for them. A page that counts in words cannot say that."""

    kept = {"settings": json.dumps({"holds": {"break_after_minutes": 50.0}, "waiting": {}})}
    assert type(Store(kept).now.break_after_minutes) is int


def test_what_was_noted_by_an_earlier_window_and_is_no_setting_any_more_is_left_out() -> None:
    noted = {"cooldown_seconds": 600, "look_if_there": True}
    cortex = Cortex({"settings": json.dumps({"holds": noted, "waiting": noted})})
    assert cortex.store.now.look_if_there
    cortex.says()
    assert cortex.heard == [{"change": {"look_if_there": True}}], "and Cortex is not asked for it"


def test_a_newer_cortex_may_have_settings_nobody_here_knows() -> None:
    cortex = Cortex()
    cortex.says(look_if_there=True, moods="many")
    assert cortex.store.now.look_if_there


def test_whoever_listens_hears_of_every_change() -> None:
    cortex = Cortex()
    for step, act in enumerate((
        cortex.says, lambda: cortex.store.change("look_if_there", True), lambda: cortex.store.give_up("look_if_there"),
        lambda: cortex.store.lose(STOPPED), lambda: cortex.says(refused={"look_if_there": "No"}),
        cortex.store.put_away,
    )):
        act()
        assert cortex.told == step + 1


def test_whoever_has_gone_is_told_no_more() -> None:
    cortex, heard = Cortex(), []
    end = cortex.store.listen(lambda: heard.append("one"))
    cortex.store.listen(lambda: heard.append("the other"))
    cortex.says()
    end()
    cortex.says()
    assert heard == ["one", "the other", "the other"]


def test_whoever_goes_while_the_others_are_told_is_not_called_any_more() -> None:
    """The first to hear of a change may close the window of the next. And Python clears away what
    nobody has a name for at any moment, also in the middle of this."""

    cortex, heard, ends = Cortex(), list[str](), list[Callable[[], None]]()

    def first() -> None:
        heard.append("the first")
        for end in ends:
            end()

    cortex.store.listen(first)
    ends.append(cortex.store.listen(lambda: heard.append("one that has gone")))
    cortex.store.listen(lambda: heard.append("the last"))
    cortex.store.lose(STOPPED)
    assert heard == ["the first", "the last"]


def test_a_cortex_that_is_back_is_not_called_away_until_it_speaks() -> None:
    """Whoever presses in that moment is heard, and nobody tells them that it does not run."""

    cortex, told = Cortex(), []
    cortex.store.lose(STARTING)
    cortex.store.listen(lambda: told.append(cortex.store.away))
    cortex.store.find()
    assert told == [None] and cortex.store.running is not False
    cortex.store.change("suggestions", False)
    assert cortex.heard == [] and cortex.store.value("suggestions") is False
    cortex.says(suggestions=True)
    assert cortex.heard == [{"change": {"suggestions": False}}]


@pytest.mark.usefixtures("meant")
def test_a_row_that_cannot_draw_a_setting_keeps_no_other_from_it() -> None:
    cortex, heard = Cortex(), []

    def broken() -> None:
        raise RuntimeError("planted")

    cortex.says()
    cortex.store.listen(broken)
    cortex.store.listen(lambda: heard.append(cortex.store.value("suggestions")))
    cortex.store.change("suggestions", False)
    assert heard == [False] and cortex.heard == [{"change": {"suggestions": False}}]


def test_whoever_has_stopped_listening_hears_nothing() -> None:
    cortex, others = Cortex(), list[int]()
    end = cortex.store.listen(lambda: others.append(1))
    cortex.store.lose(STOPPED)
    end()
    end()  # A widget may be destroyed after it has stopped by itself.
    cortex.store.lose(STOPPED)
    assert others == [1] and cortex.told == 2


# -- whether Cortex is there ------------------------------------------------


def test_what_is_said_while_cortex_is_away_is_what_every_page_says() -> None:
    store = Store()
    for away in (STARTING, STOPPED):
        store.lose(away)
        assert store.away is away and store.running is False
    store.hear({"settings": {}})
    assert store.away is None and store.running


# -- what a window up to 0.6 has kept ---------------------------------------

AS_ON_A_MAC = {
    "webcam_enabled": True, "interventions_enabled": False, "cooldown_seconds": 120,
    "daily_llm_budget_usd": 2.5, "llm_mode": "direct", "debug_llm": True, "sensitivity": 4,
    "palette_variant": "warm", "weekly_schedule": '{"monday":["on","quiet","off","on"]}',
}
AS_TEXT = {
    **{name: str(value).lower() for name, value in AS_ON_A_MAC.items()},
    "weekly_schedule": AS_ON_A_MAC["weekly_schedule"],
}


@pytest.mark.parametrize("kept", [AS_ON_A_MAC, AS_TEXT], ids=["as on a Mac", "as text"])
def test_the_older_window_is_read_however_its_preferences_give_it_back(kept: dict[str, Any]) -> None:
    assert older_choices(kept) == {
        "interventions_enabled": False, "cooldown_seconds": 120,
        "daily_llm_budget_usd": 2.5, "llm_mode": "direct", "debug_llm": True,
        "weekly_schedule": {"monday": ["on", "quiet", "off", "on"]},
    }


def test_whatever_cannot_be_read_was_not_chosen() -> None:
    kept = {"cooldown_seconds": "soon", "weekly_schedule": "{", "daily_llm_budget_usd": [], "llm_mode": None}
    assert older_choices(kept) == {}


def test_it_is_handed_over_once_and_then_there_is_no_second_copy() -> None:
    kept: dict[str, Any] = {**AS_ON_A_MAC, "drawn": "2026-12-24"}
    cortex = Cortex(kept)
    cortex.store.hear({"settings": {}, "nothing_chosen": True})
    assert cortex.heard == [{"older": older_choices(AS_ON_A_MAC)}]
    assert set(AS_ON_A_MAC) <= set(kept)
    cortex.store.lose(STOPPED)
    cortex.store.hear({"settings": {"look_if_there": True}, "nothing_chosen": False})
    assert len(cortex.heard) == 1
    assert not OLDER.keys() & kept.keys() and kept["drawn"] == "2026-12-24"


@pytest.mark.parametrize(("kept", "sites"), [
    (["example.org", " example.net ", ""], ("example.org", "example.net")), ("example.org", ("example.org",)),
    ("", ()), (None, ()), (7, ()),
])
def test_a_list_of_their_own_stays_until_somebody_says_that_it_was_read(kept: Any, sites: tuple[str, ...]) -> None:
    """Nothing takes it over, so nobody but its owner can do something with it."""

    preferences: dict[str, Any] = {"auto_distraction_block_custom_domains": kept, "sensitivity": 4}
    cortex = Cortex(preferences)
    assert cortex.store.own_sites == sites
    cortex.store.hear({"settings": {}, "nothing_chosen": True})
    cortex.store.lose(STOPPED)
    cortex.says()
    assert cortex.store.own_sites == sites and "sensitivity" not in preferences
    assert cortex.heard == []
    cortex.store.let_go_of_own_sites()
    assert cortex.store.own_sites == () and "auto_distraction_block_custom_domains" not in preferences
    cortex.store.let_go_of_own_sites()


def test_a_choice_made_since_goes_with_it() -> None:
    cortex = Cortex({"cooldown_seconds": 120})
    cortex.store.change("look_if_there", True)
    cortex.store.hear({"settings": {}, "nothing_chosen": True})
    assert cortex.heard == [{"older": {"cooldown_seconds": 120}, "change": {"look_if_there": True}}]


def test_nobody_gets_a_camera_that_opens_because_an_older_window_had_a_switch_for_it() -> None:
    kept: dict[str, Any] = {"webcam_enabled": True}
    cortex = Cortex(kept)
    cortex.store.hear({"settings": {}, "nothing_chosen": True})
    assert cortex.heard == []
    cortex.store.lose(STOPPED)
    cortex.says()
    assert "webcam_enabled" not in kept


# -- no Qt ------------------------------------------------------------------


def test_what_decides_works_without_qt() -> None:
    names = ["store", "older", "week", "speaking", "linking", "macs_sight", "macs_model", "look", "health"]
    lines = "; ".join(f"import cortex.apps.desktop_shell.views.settings.{name}" for name in names)
    code = f"{lines}; import sys; print([name for name in sys.modules if name.startswith('PySide6')])"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout.strip()) == (0, "[]"), ran.stderr
