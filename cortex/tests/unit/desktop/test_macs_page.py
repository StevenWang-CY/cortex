"""Your Macs: every state is drawn, and every press says one thing and waits for the answer."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.settings import leaf, macs
from cortex.apps.desktop_shell.views.settings.linking import (
    RELAY_GUIDE,
    GiveKey,
    Help,
    HideCode,
    Leave,
    LetIn,
    Rename,
    Share,
    ShowCode,
    SpeakApart,
    StopWaiting,
    Unlink,
    UseCode,
)
from cortex.apps.desktop_shell.views.settings.macs import MacsPage
from cortex.apps.desktop_shell.views.settings.macs_model import WRONG_KEY
from cortex.apps.desktop_shell.views.settings.macs_sight import FULL
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import MacsView, TroubleView
from cortex.scripts.desktop_scenes import STOPPED, documents
from cortex.scripts.desktop_scenes.settings import calendar, framed, scenes
from cortex.tests.support.desktop import (
    counted,
    highlights,
    main_buttons,
    place,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.settings import button, control_of, dialling, in_sight, row_of

KEY = "correct horse battery"


class Desk:
    """The page in a window, and everything that was pressed on it."""

    def __init__(self, state: str, *, height: int = 1100, **changes: Any) -> None:
        self.store = Store()
        self.store.hear({"settings": {}})
        self.page = MacsPage(self.store, calendar=calendar)
        self.presses: list[object] = []
        self.pages: list[str] = []
        self.page.pressed.connect(self.presses.append)
        self.page.page_wanted.connect(self.pages.append)
        self.rev = 0
        self.show(state, **changes)
        self.window: AppWindow = shown(self.page, width=700, height=height)

    def show(self, name: str, /, **changes: Any) -> None:
        self.rev += 1
        self.page.apply(view(name, rev=self.rev, **changes))
        pump()

    def dials(self, name: str, trouble: TroubleView | None = None) -> None:
        self.rev += 1
        self.page.apply(dialling(name, rev=self.rev, trouble=trouble))
        pump()

    def button(self, words: str) -> Button:
        return button(self.page, words)

    def words(self) -> list[str]:
        return [one.words for one in self.page.findChildren(Button) if one.isVisible()]

    def flicker(self, state: str, times: int = 1) -> None:
        """The line to the relay comes and goes, as whenever Cortex dials."""

        for _ in range(times):
            self.dials(state, view(state).trouble)
            self.show(state)

    def press(self, *keys: Qt.Key) -> None:
        for key in keys:
            QTest.keyClick(self.window.focusWidget() or self.window, key)
            pump()

    def go_to(self, words: str) -> None:
        """With Tab, as somebody who has no mouse."""

        for _ in range(60):
            self.press(Qt.Key.Key_Tab)
            at = self.window.focusWidget()
            if at is not None and spoken(at).endswith(words):
                return
        raise AssertionError(f"Tab never comes to {words!r}")


def view(name: str, /, **changes: Any) -> MacsView:
    return MacsView.model_validate({**documents("macs")[name], **changes})


# -- every state ------------------------------------------------------------


def test_every_state_of_the_contract_is_in_the_gallery() -> None:
    names = {scene.name for scene in scenes()}
    assert {f"macs, {state}" for state in documents("macs")} <= names


@pytest.mark.parametrize("state", documents("macs"))
def test_every_state_says_what_the_document_says(state: str) -> None:
    document, desk = view(state), Desk(state)
    assert (desk.page.first_line.text(), desk.page.about.text()) == (document.title, document.detail)
    assert [row.row.title.text() for row in desk.page.rows] == [mac.label for mac in document.macs]
    assert [row.row.help.text() for row in desk.page.rows] == [mac.line for mac in document.macs]
    assert len(main_buttons(desk.window)) <= 1
    trouble = document.trouble
    assert desk.page.trouble.isVisible() is (trouble is not None)
    if trouble is not None:
        assert [one.words for one in main_buttons(desk.window)] == [trouble.label]
        said = " ".join(one.text() for one in desk.page.findChildren(Text) if one.isVisible())
        assert said.count(trouble.title) == said.count(trouble.text) == 1


def controls(desk: Desk) -> dict[str, tuple[int, int, int, int]]:
    """Everything that can be pressed, and where it stands."""

    parts = [one for kind in (Button, Switch) for one in desk.page.findChildren(kind) if one.isVisible()]
    return {f"{spoken(one)} {at}": place(one, desk.window).getRect() for at, one in enumerate(parts)}


@pytest.mark.parametrize("state", ["linked", "out of touch", "another door key", "a copy", "to be unlinked"])
def test_nothing_moves_under_the_pointer_while_cortex_dials_again(state: str) -> None:
    desk = Desk(state)
    before = controls(desk)
    for trouble in (view(state).trouble, None):
        desk.dials(state, trouble)
        assert controls(desk) == before, "every minute, for as long as the relay is out of reach"
        desk.show(state)
        assert controls(desk) == before


def test_what_comes_in_the_place_of_a_button_stands_where_it_stood() -> None:
    desk = Desk("a copy")
    button = desk.button("Link this Mac again")
    stood = place(button, desk.window).topLeft()
    button.click()
    pump()
    assert place(desk.button("Enter a code"), desk.window).topLeft() == stood


def test_a_trouble_can_be_pressed_also_while_cortex_dials_again() -> None:
    desk = Desk("another door key")
    desk.dials("another door key")
    desk.button("Enter the key").click()
    assert desk.page.beginning.form is not None


def test_a_reason_is_a_sentence_however_it_comes() -> None:
    desk = Desk("linked")
    control_of(desk.page, "Goals").click()
    desk.page.refuse("the relay can’t be reached")
    assert desk.page.sharing.rows["goals"].trouble.text() == "The relay can’t be reached."


def test_before_the_first_document_it_takes_a_moment() -> None:
    page = MacsPage(Store(), calendar=calendar)
    shown(page, width=700, height=600)
    assert not [one for one in page.findChildren(Button) if one.isVisible()]
    assert page.first_line.text() == "One moment." and page.about.text() == ""


def test_without_cortex_there_are_the_names_and_nothing_that_needs_it() -> None:
    desk, wanted = Desk("linked"), list[str]()
    desk.page.remedy_wanted.connect(wanted.append)
    desk.button("Rename").setFocus(Qt.FocusReason.TabFocusReason)
    desk.store.lose(STOPPED)
    pump()
    assert (desk.page.first_line.text(), desk.page.about.text()) == (STOPPED.title, STOPPED.text)
    assert desk.words() == ["Start Cortex", "Show the log"]
    assert [one.words for one in main_buttons(desk.window)] == ["Start Cortex"]
    assert [row.row.title.text() for row in desk.page.rows] == ["MacBook Pro", "Mac Studio"]
    said = " ".join(one.text() for one in desk.page.findChildren(Text) if one.isVisible())
    for claim in ("Connected", "This Mac", "Last here", "share"):
        assert claim not in said
    assert desk.window.focusWidget() is desk.page.first_line
    desk.button("Start Cortex").click()
    assert wanted == ["start"] and desk.presses == []
    desk.store.lose(STARTING)
    assert desk.words() == [] and desk.page.first_line.text() == "Starting Cortex."
    desk.store.hear({"settings": {}})
    desk.show("linked")
    assert desk.words() == Desk("linked").words()


def test_what_was_pressed_ends_with_the_cortex_that_was_to_do_it() -> None:
    desk = Desk("linked")
    control_of(desk.page, "Goals").click()
    desk.button("Link another Mac").click()
    desk.store.lose(STOPPED)
    desk.store.hear({"settings": {}})
    desk.page.apply(view("linked", rev=1), anew=True)
    pump()
    assert control_of(desk.page, "Goals").isChecked(), "this one knows nothing of it"
    assert not desk.button("Link another Mac").busy


def test_without_cortex_and_without_a_document_the_reason_is_said() -> None:
    store = Store()
    page = MacsPage(store, calendar=calendar)
    shown(page, width=700, height=600)
    store.lose(STOPPED)
    assert (page.first_line.text(), page.about.text()) == (STOPPED.title, STOPPED.text)
    assert button(page, "Start Cortex")


def test_a_mac_alone_is_not_told_that_it_is_here() -> None:
    assert not highlights(Desk("alone").window)
    assert len(highlights(Desk("linked").window)) == 1


def test_from_one_state_to_the_next_nothing_is_left_behind() -> None:
    """Whatever came before, a document looks the same."""

    states = list(documents("macs"))
    desk = Desk(states[0])
    for state in [*states, *reversed(states)]:
        desk.show(state)
        fresh = Desk(state)
        assert desk.words() == fresh.words(), state
        assert [row.row.help.text() for row in desk.page.rows] == [row.row.help.text() for row in fresh.page.rows]
        assert desk.page.first_line.text() == fresh.page.first_line.text()
        desk.window.activateWindow()


def test_the_page_does_not_grow_with_every_document() -> None:
    desk = Desk("alone")
    parts: dict[str, list[int]] = {}
    for _ in range(3):
        for state in documents("macs"):
            desk.show(state)
            parts.setdefault(state, []).append(len(desk.page.findChildren(QWidget)))
    assert {state: counts for state, counts in parts.items() if counts[1] != counts[2]} == {}


def test_an_older_document_is_ignored_unless_cortex_has_begun_anew() -> None:
    desk = Desk("linked")
    desk.rev = 10
    desk.show("out of touch")
    desk.page.apply(view("linked", rev=3))
    assert desk.page.first_line.text() == "Cortex can’t reach Mac Studio."
    desk.page.apply(view("linked", rev=3), anew=True)
    assert desk.page.first_line.text() == "MacBook Pro and Mac Studio are linked."


def test_a_document_that_comes_by_itself_leaves_the_keyboard_where_it_is() -> None:
    desk = Desk("another door key")
    switch = desk.page.sharing.rows["goals"].control
    switch.setFocus()
    desk.show("linked")
    assert "Link another Mac" in desk.words() and desk.window.focusWidget() is switch


def test_the_same_document_again_paints_nothing() -> None:
    desk = Desk("clocks disagree")
    pump()
    with counted() as count:
        desk.show("clocks disagree")
    assert (count.paints, count.layouts) == (0, 0)


# -- linking ----------------------------------------------------------------


def test_the_first_link_needs_a_relay_and_its_key() -> None:
    desk = Desk("alone")
    desk.button("Link another Mac").click()
    form = desk.page.beginning.form
    assert form is not None and desk.window.focusWidget() is form.fields[0].line
    assert [one.line.echoMode() for one in form.fields] == [QLineEdit.EchoMode.Normal, QLineEdit.EchoMode.Password]
    form.fields[0].line.setText("wss://Relay.Example.org/")
    form.fields[1].line.setText(KEY)
    QTest.keyClick(form.fields[1].line, Qt.Key.Key_Return)
    assert desk.presses == [ShowCode("relay.example.org", KEY)]
    assert form.go.busy
    QTest.keyClick(form.fields[1].line, Qt.Key.Key_Return)
    assert len(desk.presses) == 1, "it waits for an answer"
    desk.show("inviting")
    assert desk.page.beginning.form is None and desk.page.code.isVisible()


def test_what_makes_no_sense_is_not_sent() -> None:
    desk = Desk("alone")
    desk.button("Link another Mac").click()
    form = desk.page.beginning.form
    form.fields[0].line.setText("relay.example.org")
    form.fields[1].line.setText("short")
    desk.button("Show a code").click()
    assert not desk.presses and not form.go.busy
    assert "at least sixteen" in form.fields[1].trouble.text()
    assert desk.window.focusWidget() is form.fields[1].line


def test_the_guide_to_the_relay_is_one_press_away() -> None:
    desk = Desk("alone")
    desk.button("Link another Mac").click()
    desk.button("How to run a relay").click()
    assert desk.pages == [RELAY_GUIDE] and not desk.presses


def test_whoever_gives_up_is_back_where_they_began() -> None:
    desk = Desk("alone")
    for leave in (lambda: desk.button("Never mind").click(), lambda: QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Escape)):
        desk.button("Link another Mac").click()
        leave()
        pump()
        assert desk.page.beginning.form is None and desk.window.isVisible()
        assert desk.window.focusWidget() is desk.button("Link another Mac")


def test_with_a_link_the_relay_is_known() -> None:
    desk = Desk("linked")
    desk.button("Link another Mac").click()
    assert desk.presses == [ShowCode()] and desk.button("Link another Mac").busy


def test_a_code_from_another_mac() -> None:
    desk = Desk("alone")
    desk.button("Enter a code").click()
    form = desk.page.beginning.form
    form.fields[0].line.setText("relay.example.org/k7qm2xpd9rtw4hnb")
    desk.button("Link this Mac").click()
    assert desk.presses == [UseCode("relay.example.org", "K7QM-2XPD-9RTW-4HNB")]
    desk.show("joining")
    desk.button("Stop waiting").click()
    assert desk.presses[-1] == StopWaiting()


def test_the_code_can_be_copied_whole_and_is_spelled_for_those_who_listen(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(leaf, "say", lambda part, words: heard.append(words))
    desk = Desk("inviting")
    told = [one.text() for one in desk.page.code.findChildren(Text) if one.isVisible()]
    assert "There, they go under Settings, Your Macs, “Enter a code”." in told
    assert desk.page.first_line.text() == "Type both lines on the other Mac."
    assert f"Until {calendar().clock(view('inviting').invitation.until)}" in told
    QGuiApplication.clipboard().clear()
    desk.button("Copy").click()
    assert QGuiApplication.clipboard().text() == "relay.example.org/K7QM-2XPD-9RTW-4HNB"
    assert desk.page.code.copy.words == "Copied" and heard == ["Copied"]
    assert spoken(desk.page.code.code) == "K 7 Q M, 2 X P D, 9 R T W, 4 H N B"
    until(lambda: desk.page.code.copy.words == "Copy")
    desk.button("Stop showing it").click()
    assert desk.presses == [HideCode()]


@pytest.mark.parametrize(("words", "yes"), [("Let it in", True), ("Turn it away", False)])
def test_the_mac_at_the_door_gets_one_answer(words: str, yes: bool) -> None:
    desk = Desk("somebody at the door")
    buttons = desk.page.door.buttons
    desk.button(words).click()
    desk.show("somebody at the door")  # Something else has changed.
    for one in buttons:
        one.click()
    assert desk.presses == [LetIn(yes)] and all(one.busy for one in buttons)
    desk.button(words).notice()
    assert spoken(desk.button(words)) == "One moment…"
    desk.show("somebody at the door", arrival={"label": "iMac", "model": "Mac15,4"})
    assert not any(one.busy for one in buttons), "that is another one"


# -- while somebody types ---------------------------------------------------


@pytest.mark.parametrize("by_key", [False, True])
def test_the_line_to_the_relay_may_come_and_go_while_somebody_types(by_key: bool) -> None:
    """What they type is a secret. The second half of it must not go anywhere else."""

    desk = Desk("another door key")
    if by_key:
        desk.go_to("Enter the key")
        desk.press(Qt.Key.Key_Space)
    else:
        desk.button("Enter the key").click()
    form = desk.page.beginning.form
    for at, letter in enumerate("correct horse battery staple"):
        if at in (13, 20):
            desk.flicker("another door key", times=2)
            desk.show("another door key", state="connecting", trouble=None)
        QTest.keyClicks(desk.window.focusWidget(), letter)
    assert desk.page.beginning.form is form and form.fields[0].text == "correct horse battery staple"
    assert desk.window.focusWidget() is form.fields[0].line
    desk.press(Qt.Key.Key_Return)
    assert desk.presses == [GiveKey("correct horse battery staple")]


@pytest.mark.parametrize("ways", [["Link another Mac"], ["Enter a code"]])
def test_a_form_that_was_begun_goes_only_when_a_document_answers_it(ways: list[str]) -> None:
    desk = Desk("alone")
    for words in ways:
        desk.button(words).click()
    form = desk.page.beginning.form
    form.fields[0].line.setText("relay.exam")
    for state in ("alone", "alone"):
        desk.show(state, speaks_apart=True)
    assert desk.page.beginning.form is form and form.fields[0].text == "relay.exam"
    desk.show("inviting" if ways == ["Link another Mac"] else "joining")
    assert desk.page.beginning.form is None


def test_a_link_through_another_relay_is_typed_in_peace() -> None:
    desk = Desk("kept back")
    desk.button("Link through another relay").click()
    desk.button("Begin a new link").click()
    form = desk.page.beginning.form
    QTest.keyClicks(form.fields[0].line, "relay.other.org")
    y = form.mapTo(desk.page.content, form.rect().topLeft()).y()
    desk.flicker("kept back")
    desk.show("linked")  # The relay has brought what it kept.
    assert desk.page.beginning.form is form and desk.window.focusWidget() is form.fields[0].line
    assert form.fields[0].text == "relay.other.org"
    assert abs(form.mapTo(desk.page.content, form.rect().topLeft()).y() - y) < 120, "and it stays where it is"
    desk.button("Never mind").click()
    assert desk.window.focusWidget() is desk.button("Link another Mac")


def test_what_is_being_typed_is_still_there_when_cortex_comes_back() -> None:
    desk = Desk("alone")
    desk.button("Enter a code").click()
    form = desk.page.beginning.form
    form.fields[0].line.setText("relay.example.org/K7QM")
    desk.store.lose(STOPPED)
    pump()
    assert not form.isVisible() and desk.window.focusWidget() is desk.page.first_line
    desk.store.hear({"settings": {}})
    desk.show("alone")
    assert form.isVisible() and form.fields[0].text == "relay.example.org/K7QM"


def test_a_form_that_goes_leaves_nothing_to_press_under_the_keyboard() -> None:
    desk = Desk("alone")
    desk.go_to("Enter a code")
    desk.press(Qt.Key.Key_Return)
    desk.show("joining")
    assert desk.window.focusWidget() is desk.page.first_line
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Space)
    assert desk.presses == []


def test_a_wrong_key_is_said_where_it_was_typed_and_can_be_corrected() -> None:
    desk = Desk("another door key")
    desk.button("Enter the key").click()
    form = desk.page.beginning.form
    form.fields[0].line.setText(KEY)
    desk.button("Use this key").click()
    assert form.go.busy
    desk.show("another door key", state="connecting", trouble=None)
    assert form.go.busy
    desk.show("another door key")
    assert not form.go.busy and form.fields[0].trouble.text() == WRONG_KEY and form.fields[0].text == KEY
    QTest.keyClicks(form.fields[0].line, "x")
    desk.flicker("another door key")
    assert form.fields[0].trouble.text() == "", "whoever types on has read it"
    desk.button("Use this key").click()
    desk.show("linked")
    assert desk.page.beginning.form is None and desk.presses == [GiveKey(KEY), GiveKey(f"{KEY}x")]


# -- a press waits for the document that shows it ---------------------------


def test_a_switch_stays_as_it_was_pressed_whatever_else_is_told() -> None:
    desk = Desk("linked")
    goals = control_of(desk.page, "Goals")
    goals.click()
    desk.show("both here")  # The other one has woken up.
    assert not goals.isChecked() and desk.presses == [Share("goals", False)]
    desk.show("both here", shares_goals=False)
    desk.show("both here", shares_goals=True)
    assert goals.isChecked(), "after the answer, what the document says holds"


def test_a_new_name_stays_whatever_else_is_told() -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    QTest.keyClicks(desk.window.focusWidget(), "Kitchen")
    desk.press(Qt.Key.Key_Return)
    desk.show("both here")
    row = desk.page.rows[0]
    assert row.row.title.text() == "Kitchen" and row.rename.busy


def test_a_code_is_not_used_twice() -> None:
    desk = Desk("alone")
    desk.button("Enter a code").click()
    desk.page.beginning.form.fields[0].line.setText("relay.example.org/k7qm2xpd9rtw4hnb")
    desk.button("Link this Mac").click()
    desk.show("alone")
    desk.button("Link this Mac").click()
    assert len(desk.presses) == 1 and desk.page.beginning.form.go.busy


def test_what_nobody_answers_is_said_although_other_things_are_told(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 60)
    desk = Desk("linked")
    control_of(desk.page, "Goals").click()
    desk.show("both here")
    row = desk.page.sharing.rows["goals"]
    until(row.trouble.isVisible)
    assert control_of(desk.page, "Goals").isChecked() and row.trouble.text() == as_said(NOT_TAKEN)
    desk.show("both here", shares_goals=False)
    assert not control_of(desk.page, "Goals").isChecked() and not row.trouble.isVisible(), "only late"


def test_an_answer_ends_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    monkeypatch.setattr(macs, "_PATIENCE_MS", 30)
    desk = Desk("linked")
    control_of(desk.page, "Goals").click()
    desk.button("Link another Mac").click()
    desk.show("inviting", shares_goals=False)
    assert not [timer for timer in desk.page.findChildren(QTimer) if timer.isActive()]
    ended: list[bool] = []
    leaf.QTimer.singleShot(120, lambda: ended.append(True))
    until(lambda: bool(ended))
    assert not desk.page.sharing.rows["goals"].trouble.isVisible() and not desk.page.beginning.why.isVisible()
    desk.show("linked")
    assert "answered" not in " ".join(one.text() for one in desk.page.findChildren(Text) if one.isVisible())


# -- what can go wrong ------------------------------------------------------


def test_a_new_door_key_is_typed_where_the_trouble_is() -> None:
    desk = Desk("another door key")
    desk.button("Enter the key").click()
    form = desk.page.beginning.form
    assert form.mapTo(desk.page.content, form.rect().topLeft()).y() < desk.page.rows[0].y() + desk.page.rows[0].parentWidget().y()
    form.fields[0].line.setText(KEY)
    desk.button("Use this key").click()
    assert desk.presses == [GiveKey(KEY)]


def test_link_again_leads_to_both_ways() -> None:
    desk = Desk("a copy")
    desk.button("Link this Mac again").click()
    assert [one.words for one in desk.page.beginning.buttons] == ["Enter a code", "Begin a new link", "Never mind"]
    assert desk.window.focusWidget() is desk.button("Enter a code") and not desk.presses
    desk.button("Begin a new link").click()
    assert len(desk.page.beginning.form.fields) == 2
    desk.show("a copy")
    assert desk.page.beginning.form is not None, "what somebody types is not taken away"
    desk.button("Never mind").click()
    assert desk.button("Link this Mac again").isVisible()


def test_what_is_done_outside_of_cortex_does_not_wait_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macs, "_PATIENCE_MS", 30)
    desk = Desk("clocks disagree")
    desk.button("Open Date & Time").click()
    assert desk.presses == [Help("check_clock")]
    assert not desk.button("Open Date & Time").busy
    ended: list[bool] = []
    leaf.QTimer.singleShot(100, lambda: ended.append(True))
    until(lambda: bool(ended))
    assert not desk.page.trouble.why.isVisible(), "nobody says that Cortex has not answered"


def test_trying_again_waits() -> None:
    trouble = {"title": "No network.", "text": "The Macs catch up later.", "act": "retry", "label": "Try now"}
    desk = Desk("out of touch", trouble=trouble)
    desk.button("Try now").click()
    assert desk.presses == [Help("retry")] and desk.page.trouble.button.busy
    desk.show("out of touch", trouble=trouble, speaks_apart=True)
    assert desk.page.trouble.button.busy
    desk.show("out of touch", state="connecting", trouble=trouble)
    assert desk.page.trouble.button.busy, "it is trying"
    desk.show("out of touch", trouble=trouble)
    assert not desk.page.trouble.button.busy, "it has tried"


def test_a_trouble_can_lead_to_leaving() -> None:
    trouble = {"title": "Something.", "text": "", "act": "leave", "label": "Leave the link"}
    desk = Desk("out of touch", trouble=trouble)
    desk.button("Leave the link").click()
    assert desk.page.leaving.ask.is_open and not desk.presses


def test_a_press_that_came_to_nothing_says_so_where_it_was_pressed() -> None:
    desk = Desk("linked")
    row = desk.page.sharing.rows["goals"]
    row.control.click()
    assert desk.presses == [Share("goals", False)] and not row.control.isChecked()
    desk.page.refuse("The relay can’t be reached.")
    assert row.control.isChecked() and row.trouble.text() == "The relay can’t be reached."
    desk.show("both here")
    assert row.trouble.isVisible(), "that the other one woke up is no answer"
    row.control.click()
    assert not row.trouble.isVisible()


@pytest.mark.parametrize(("state", "press", "words", "why"), [
    ("somebody at the door", LetIn(True), "Let it in", lambda page: page.door.why),
    ("inviting", HideCode(), "Stop showing it", lambda page: page.code.why),
    ("joining", StopWaiting(), "Stop waiting", lambda page: page.waiting.why),
    ("linked", ShowCode(), "Link another Mac", lambda page: page.beginning.why),
])
def test_every_button_has_a_place_for_why_it_was_no_use(state: str, press: Any, words: str, why: Any) -> None:
    desk = Desk(state)
    desk.button(words).click()
    assert desk.presses == [press] and desk.button(words).busy
    desk.page.refuse("The relay can’t be reached.", press)
    assert why(desk.page).isVisible() and why(desk.page).text() == "The relay can’t be reached."
    assert not desk.button(words).busy
    pressed, reason = desk.button(words), why(desk.page)
    apart = reason.mapTo(desk.window, reason.rect().topLeft()).y() - pressed.mapTo(desk.window, pressed.rect().bottomLeft()).y()
    assert 0 <= apart < 30, "right under it"
    desk.button(words).click()
    assert not why(desk.page).isVisible()


@pytest.mark.parametrize("size", [SettingsPage.LEAST, SettingsPage.SIZE])
def test_why_a_switch_went_back_can_be_seen_at_every_size(size: tuple[int, int]) -> None:
    store = Store()
    store.hear({"settings": {}})
    page = MacsPage(store, calendar=calendar)
    page.apply(view("linked"))
    window = framed("macs", page, store, size)
    window.show()
    pump()
    page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
    page.apart.control.click()
    page.refuse("The relay can’t be reached.")
    pump()
    assert not page.apart.control.isChecked() and in_sight(page.apart.trouble, page)


def test_a_refusal_of_something_else_does_not_stand_in_the_form() -> None:
    desk = Desk("alone")
    desk.button("Link another Mac").click()
    desk.page.sharing.rows["goals"].control.click()
    desk.page.refuse("It could not be saved.")
    assert desk.page.beginning.form.fields[0].trouble.text() == ""
    assert desk.page.sharing.rows["goals"].trouble.text() == "It could not be saved."


def test_what_came_to_nothing_is_put_away_with_the_page() -> None:
    desk = Desk("linked")
    desk.page.sharing.rows["goals"].control.click()
    desk.page.refuse("The relay can’t be reached.")
    desk.page.hide()
    desk.page.show()
    pump()
    assert not desk.page.sharing.rows["goals"].trouble.isVisible()


def test_in_a_form_the_reason_stands_under_what_was_typed() -> None:
    desk = Desk("alone")
    desk.button("Enter a code").click()
    form = desk.page.beginning.form
    form.fields[0].line.setText("relay.example.org/k7qm2xpd9rtw4hnb")
    desk.button("Link this Mac").click()
    desk.page.refuse("Nobody waits with this code.")
    assert form.fields[0].trouble.text() == "Nobody waits with this code."
    assert form.fields[0].text == "relay.example.org/k7qm2xpd9rtw4hnb" and not form.go.busy
    assert not desk.page.beginning.why.isVisible(), "once is enough"


def test_nobody_waits_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macs, "_PATIENCE_MS", 30)
    desk = Desk("linked")
    desk.button("Link another Mac").click()
    until(desk.page.beginning.why.isVisible)
    assert "has not answered" in desk.page.beginning.why.text()
    assert not desk.button("Link another Mac").busy


# -- each Mac ---------------------------------------------------------------


def test_this_mac_is_renamed_where_its_name_stands() -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    line = desk.window.focusWidget()
    assert line.text() == "MacBook Pro" and line.selectedText() == "MacBook Pro"
    QTest.keyClicks(line, "  Kitchen   table ")
    QTest.keyClick(line, Qt.Key.Key_Return)
    pump()
    row = desk.page.rows[0]
    assert desk.presses == [Rename("Kitchen table")] and row.row.title.text() == "Kitchen table"
    assert row.rename.busy
    assert desk.window.focusWidget() is row.rename
    macs_now = [{**mac, "label": "Kitchen table"} if mac["here"] else mac for mac in documents("macs")["linked"]["macs"]]
    desk.show("linked", macs=macs_now)
    assert desk.page.rows[0] is row and not row.rename.busy
    assert spoken(row.rename) == "Kitchen table, Rename"


def test_a_name_that_is_not_taken_goes_back() -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    QTest.keyClicks(desk.window.focusWidget(), "Kitchen")
    QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
    desk.page.refuse("Cortex isn’t running.")
    assert desk.page.rows[0].row.title.text() == "MacBook Pro"


@pytest.mark.parametrize("typed", ["", "   ", "MacBook Pro"])
def test_no_name_and_the_same_name_change_nothing(typed: str) -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    line = desk.window.focusWidget()
    line.clear()
    QTest.keyClicks(line, typed)
    QTest.keyClick(line, Qt.Key.Key_Return)
    pump()
    assert not desk.presses and desk.button("Rename").isVisible()


def test_escape_keeps_the_old_name_and_the_window() -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    QTest.keyClicks(desk.window.focusWidget(), "Kitchen")
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Escape)
        pump()
    assert not desk.presses and desk.window.isVisible() and desk.button("Rename").isVisible()


def test_whoever_goes_elsewhere_stays_there() -> None:
    desk = Desk("linked")
    desk.button("Rename").click()
    elsewhere = desk.page.sharing.rows["day"].control
    elsewhere.setFocus()
    pump()
    assert desk.window.focusWidget() is elsewhere and desk.page.rows[0].naming is None


def test_another_mac_is_unlinked_after_one_question() -> None:
    desk = Desk("linked")
    row = desk.page.rows[1]
    desk.button("Unlink").click()
    assert not desk.presses and "gets nothing new" in row.row.help.text()
    desk.show("both here")
    assert row.unlink.is_open and "gets nothing new" in row.row.help.text(), "news does not close a question"
    row.unlink.choices[1].click()
    assert not desk.presses and row.row.help.text() == "Connected"
    desk.button("Unlink").click()
    assert "gets nothing new" in spoken(row.unlink.choices[0].parentWidget()), "read out with the question"
    assert [one.words for one in row.unlink.choices] == ["Unlink it", "Never mind"]
    assert row.unlink.choices[0].kind == "stop"
    row.unlink.choices[0].click()
    assert desk.presses == [Unlink("studio")] and row.unlink.button.busy
    desk.show("both here", speaks_apart=True)
    assert row.unlink.button.busy


def test_the_mark_is_where_the_person_is() -> None:
    desk = Desk("both here")
    rows = list(desk.page.rows)

    def marked() -> list[str]:
        return [
            row.row.title.text() for row in desk.page.rows
            if row.row.mark is not None and row.row.mark.isVisible()
        ]

    assert marked() == ["MacBook Pro"]
    desk.show("used elsewhere")
    assert marked() == ["Mac Studio"] and list(desk.page.rows) == rows, "nothing else has changed"
    desk.show("alone")
    assert marked() == [], "with one Mac there is nothing to find"


def test_what_is_to_be_unlinked_is_not_unlinked_again() -> None:
    desk = Desk("to be unlinked")
    assert "Unlink" not in desk.words() and desk.page.rows[1].unlink is None


def test_eight_macs_are_as_many_as_there_can_be() -> None:
    """The button that offers a ninth would lead to a code that is good for nothing."""

    eight = [{**mac, "id": f"{at}", "here": at == 0} for at, mac in enumerate(documents("macs")["linked"]["macs"] * 4)]
    desk = Desk("linked", macs=eight)
    assert "Link another Mac" not in desk.words() and not main_buttons(desk.window)
    assert FULL in [one.text() for one in desk.page.beginning.findChildren(Text) if one.isVisible()]
    desk.show("linked", macs=eight[:7])
    assert desk.button("Link another Mac").kind == "plain"


def test_one_return_too_many_unlinks_nobody() -> None:
    three = [*documents("macs")["linked"]["macs"], {**documents("macs")["linked"]["macs"][1], "id": "mini", "label": "Mac mini"}]
    desk = Desk("linked", macs=three)
    desk.go_to("Mac Studio, Unlink")
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Return)
    assert desk.presses == [], "the question waits at the way out"
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Backtab, Qt.Key.Key_Return)
    assert desk.presses == [Unlink("studio")]
    desk.show("linked", macs=[three[0], three[2]])
    assert desk.window.focusWidget() is desk.page.first_line
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Return, Qt.Key.Key_Space)
    assert desk.presses == [Unlink("studio")]


def test_one_return_too_many_sends_no_empty_form(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    desk = Desk("alone")
    desk.go_to("Link another Mac")
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Return)
    form = desk.page.beginning.form
    assert form is not None and not form.fields[0].trouble.isVisible() and not desk.presses


def test_one_return_too_many_at_the_door_changes_nothing_else() -> None:
    desk = Desk("somebody at the door")
    desk.go_to("Let it in")
    desk.press(Qt.Key.Key_Return)
    desk.show("both here")
    assert desk.window.focusWidget() is desk.page.first_line
    desk.press(Qt.Key.Key_Return, Qt.Key.Key_Space)
    assert desk.presses == [LetIn(True)]


def test_leaving_asks_one_question_and_says_what_it_means() -> None:
    desk = Desk("linked")
    desk.button("Stop linking this Mac").click()
    assert not desk.presses
    shown_words = desk.page.leaving.meaning.text()
    assert desk.page.leaving.meaning.isVisible()
    assert shown_words == "Stop linking this Mac? What it has stays here. The others get a new key."
    desk.button("Never mind").click()
    assert not desk.presses and not desk.page.leaving.meaning.isVisible()
    desk.button("Stop linking this Mac").click()
    desk.button("Stop linking").click()
    assert desk.presses == [Leave()] and desk.page.leaving.ask.button.busy
    assert desk.page.leaving.ask.button.kind == "plain", "it only asks"


def test_a_mac_alone_has_nothing_to_leave() -> None:
    desk = Desk("alone")
    assert "Stop linking this Mac" not in desk.words() and "Unlink" not in desk.words()
    assert "Go on suggesting" not in " ".join(one.text() for one in desk.page.findChildren(Text) if one.isVisible())


# -- what they share --------------------------------------------------------


def test_a_pause_is_always_shared_and_has_no_switch() -> None:
    desk = Desk("linked")
    always = row_of(desk.page, "Pause and quiet hours")
    assert not always.findChildren(Switch) and always.help.text() == "Pausing one pauses all."
    assert "Always" in [one.text() for one in always.findChildren(Text) if one.isVisible()]


@pytest.mark.parametrize(("words", "what"), [
    ("Your day and its totals", "day"), ("Goals", "goals"),
    ("Open tabs and file, so you can carry on elsewhere", "workspace"),
])
def test_each_switch_shares_what_its_words_say(words: str, what: str) -> None:
    desk = Desk("linked", **{f"shares_{what}": False})
    switch = control_of(desk.page, words)
    assert not switch.isChecked() and spoken(switch) == words
    switch.click()
    assert desk.presses == [Share(what, True)]
    desk.show("linked", **{f"shares_{one}": one == what for one in ("day", "goals", "workspace")})
    assert switch.isChecked()
    others = [row.control for name, row in desk.page.sharing.rows.items() if name != what]
    assert len(others) == 2 and not any(other.isChecked() for other in others)


def test_whether_to_speak_when_the_others_are_out_of_reach() -> None:
    desk = Desk("out of touch")
    control_of(desk.page, "Go on suggesting while the others can’t be reached").click()
    assert desk.presses == [SpeakApart(True)]
    desk.show("out of touch, speaking")
    assert desk.page.apart.control.isChecked()


def test_what_would_be_shared_is_said_before_anything_is() -> None:
    desk = Desk("alone")
    assert not desk.page.sharing.isVisible()
    desk.button("Link another Mac").click()
    assert desk.page.sharing.isVisible() and desk.page.sharing.heading.text() == "What they will share"
    desk.show("linked")
    assert desk.page.sharing.heading.text() == "What they share"


# -- the keyboard -----------------------------------------------------------


def test_whoever_came_by_key_sees_where_they_are_when_the_buttons_change() -> None:
    desk = Desk("a copy")
    button = desk.button("Link this Mac again")
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(button, Qt.Key.Key_Space)
    pump()
    first = desk.button("Enter a code")
    assert desk.window.focusWidget() is first and focus.ring_of(first).around is first


def test_whoever_listens_hears_how_it_stands_once(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(text, "say", lambda part, words: heard.append(words))
    desk = Desk("linked")
    desk.show("out of touch")
    desk.show("out of touch", speaks_apart=True)
    assert heard == ["Cortex can’t reach Mac Studio."]
