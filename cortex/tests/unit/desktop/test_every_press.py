"""Whatever there is to press in the app, pressed by its name, and who hears of it.

A wire that nobody has joined looks like any other button. So the table says for every view what
each press comes to, and a button that is new or gone turns it red. The second test goes through the
signals of all windows, whether they can be pressed or not.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject

from cortex._version import VERSION
from cortex.apps.desktop_shell.views.now import Trouble
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.setup.progress import STOPS
from cortex.libs.config.settings import LLMConfig
from cortex.scripts.desktop_scenes import documents
from cortex.services.llm_engine.standing import given
from cortex.tests.support.desktop import pump
from cortex.tests.unit.desktop.every_press import IN_VAIN, Hand, View, everything, listeners

STOPPED = Trouble("stopped", "11:31")
AHEAD = given(LLMConfig(), code=False, at=1_797_949_680_000).model_dump(mode="json")
Scene = Callable[[Hand], View]


# -- where somebody is --------------------------------------------------------


def in_the_menu(state: str = "two Macs", *, trouble: Trouble | None = None, card: bool = False) -> Scene:
    def scene(hand: Hand) -> View:
        hand.tells("DAY_VIEW", "day", state)
        if card:
            hand.windows.show()
            hand.tells("SUGGESTION_VIEW", "suggestion", "proposed")
            hand.windows.main.activateWindow()
            pump()
        if trouble is not None:
            hand.stands("stopped", trouble)
        assert hand.windows.menu is not None
        return hand.windows.menu.menu

    return scene


def today(state: str = "two Macs", *, trouble: Trouble | None = None, alone: bool = False) -> Scene:
    def scene(hand: Hand) -> View:
        hand.tells("DAY_VIEW", "day", state)
        if alone:
            hand.engine.tells("CONNECTED", {"programs": []})
        hand.windows.show()
        if trouble is not None:
            hand.stands("stopped", trouble)
        pump()
        return hand.windows.main.today

    return scene


def days(*, day: str = "", answer: bool = True) -> Scene:
    def scene(hand: Hand) -> View:
        hand.tells("DAY_VIEW", "day", "two Macs")
        hand.windows.show()
        hand.windows.main.show_place("days")
        pump()
        if answer:
            hand.answers("DAYS_VIEW", documents("days")["some days"])
        else:
            hand.windows.main.days.apply_no_days()
        if day:
            hand.windows.main.days.open_day(day)
            hand.answers("SESSIONS", {"day": day, "erasing": "All of it goes."}, to="REQUEST_SESSIONS")
        pump()
        return hand.windows.main.days

    return scene


def settings(
    page: str, *, macs: str = "linked", trouble: Trouble | None = None,
    then: Callable[[Hand], object] | None = None, whole: bool = False, **chosen: Any,
) -> Scene:  # fmt: skip
    """One page, or the ``whole`` place with the list of them."""

    def scene(hand: Hand) -> View:
        hand.tells("MACS_VIEW", "macs", macs)
        hand.engine.tells("SETTINGS_SYNC", {"settings": chosen})
        hand.windows.show(page)
        if trouble is not None:
            hand.stands("stopped", trouble)
        if then is not None:
            then(hand)
        pump()
        frame = hand.windows.main.settings
        return frame if whole else frame._pages.currentWidget()

    return scene


def on_focus(state: str, **chosen: Any) -> Scene:
    return settings("focus", then=lambda hand: hand.tells("FOCUS_VIEW", "focus", state), **chosen)


def on_camera(state: str, **chosen: Any) -> Scene:
    return settings("camera", then=lambda hand: hand.tells("CAMERA_VIEW", "camera", state), **chosen)


def the_card(state: str) -> Scene:
    def scene(hand: Hand) -> View:
        hand.tells("SUGGESTION_VIEW", "suggestion", state)
        # Long enough ago that somebody means what they press.
        hand.windows.card._offer._since -= 1_000
        return hand.windows.card

    return scene


def first_day(stop: int) -> Scene:
    def scene(hand: Hand) -> View:
        hand.engine.tells("SETTINGS_SYNC", {"settings": {}})
        hand.windows.show()
        window = hand.windows.first_day
        assert window is not None
        window.go_to(stop)
        pump()
        return window

    return scene


def a_request(state: str) -> Scene:
    def scene(hand: Hand) -> View:
        hand.engine.tells("SETTINGS_SYNC", {"settings": {"claude": True}})
        hand.tells("REQUEST_VIEW", "request", state)
        # Long enough ago that somebody can have read it.
        hand.windows.request.request.asking._came -= 1_000
        return hand.windows.request

    return scene


def about_claude(hand: Hand) -> ClaudePage:
    [page] = hand.windows.main.findChildren(ClaudePage)
    return page


def an_example(hand: Hand) -> None:
    page = about_claude(hand)
    page.what_goes.example.click()
    hand.tells("REQUEST_VIEW", "request", "an example")
    page.request.asking._came -= 1_000


def what_went(hand: Hand) -> None:
    pump()
    hand.answers("WENT_VIEW", documents("went")["one"])
    about_claude(hand).what_goes.read.click()


def a_question(hand: Hand) -> View:
    hand.tells("QUESTION_VIEW", "question", "the first one")
    # Long enough ago that the click was not meant for the window behind it.
    hand.windows.question._came -= 1_000
    return hand.windows.question


def breathing(hand: Hand) -> View:
    screen = hand.windows.breathing
    screen._first_breath = screen._clock()
    screen.show()
    pump()
    return screen


PLACES: dict[str, tuple[Scene, str]] = {
    "the menu": (in_the_menu(), ""),
    "the menu, paused": (in_the_menu("paused"), "the menu"),
    "the menu, quiet": (in_the_menu("quiet"), "the menu"),
    "the menu, with a card": (in_the_menu(card=True), "the menu"),
    "the menu, stopped": (in_the_menu(trouble=STOPPED), "the menu"),
    "Today": (today(), ""),
    "Today, the first minutes": (today("the first minutes"), "Today"),
    "Today, no goal": (today("no goal"), "Today"),
    "Today, quiet": (today("quiet"), "Today"),
    "Today, nothing connected": (today(alone=True), "Today"),
    "Today, paused": (today("paused"), "Today"),
    "Today, in the evening": (today("day ended"), ""),
    "Today, stopped": (today(trouble=STOPPED), ""),
    "Today, a file that is damaged": (today(trouble=Trouble("unreadable")), ""),
    "Days": (days(), ""),
    "Days, that nobody could read": (days(answer=False), ""),
    "Days, one of them": (days(day="2026-12-21"), ""),
    "Settings": (settings("general", whole=True), ""),
    "Settings, stopped": (settings("general", whole=True, trouble=STOPPED), "Settings"),
    "Interruptions": (settings("interruptions", offer_breaks="every"), ""),
    "Interruptions, some hours": (
        settings("interruptions", offer_breaks="every", quiet_hours={"monday": ((9, 11),)}), "Interruptions",
    ),
    "Interruptions, silent about two": (
        settings("interruptions", then=lambda hand: hand.tells("SPOKEN_VIEW", "spoken", "silent about two")),
        "Interruptions",
    ),
    "Your Macs": (settings("macs"), ""),
    "Your Macs, one": (settings("macs", macs="alone"), "Your Macs"),
    "Your Macs, a code": (settings("macs", macs="inviting"), "Your Macs"),
    "Your Macs, somebody at the door": (settings("macs", macs="somebody at the door"), "Your Macs"),
    "Your Macs, clocks": (settings("macs", macs="clocks disagree"), "Your Macs"),
    "Browser and editor": (settings("programs"), ""),
    "Focus and strain": (on_focus("with one thing"), ""),
    "Focus and strain, said so": (on_focus("said so"), "Focus and strain"),
    "Focus and strain, two are silent": (on_focus("two are silent"), "Focus and strain"),
    "Camera": (on_camera("closed"), ""),
    "Camera, two of them": (on_camera("two cameras", look_if_there=True), "Camera"),
    "Camera, forbidden": (on_camera("forbidden", look_if_there=True), "Camera"),
    "Camera, while they work": (on_camera("it sees them", look_at_work=True), ""),
    "Claude": (settings("claude", claude=True), ""),
    "Claude, asked beforehand": (settings("claude", claude=True, claude_ahead=AHEAD), "Claude"),
    "Claude, an example": (settings("claude", then=an_example, claude=True), ""),
    "Claude, what went": (settings("claude", then=what_went, claude=True), ""),
    "Claude, off": (settings("claude"), ""),
    "Privacy": (settings("privacy"), ""),
    "Diagnostics": (settings("diagnostics"), ""),
    **{
        f"the first day, {name}": (first_day(stop), "the first day, What it does" if stop else "")
        for stop, (_, name) in enumerate(STOPS)
    },
    "a card": (the_card("proposed"), ""),
    "a card, and Claude": (the_card("Claude can be asked"), "a card"),
    "a card, two steps": (the_card("two steps"), "a card"),
    "a card, done": (the_card("done"), ""),
    "a card, not taken back": (the_card("not taken back"), "a card, done"),
    "a card, a break": (the_card("a break"), "a card"),
    "a request": (a_request("shown"), ""),
    "a question": (a_question, ""),
    "a break": (breathing, ""),
}
"""Where somebody is, and the place whose buttons are there as well, and need not be pressed again."""


# -- what comes of it ----------------------------------------------------------

RULES = (
    "openUrl "
    "https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data"
)
PRESSES: dict[str, dict[str, str]] = {
    "the menu": {
        "finish the failing parser test": "goes to MainWindow* today",
        "Pause / 15 min": "PAUSE_ACT kind=pause minutes=15",
        "Pause / 1 hour": "PAUSE_ACT kind=pause minutes=60",
        "Pause / Until I say": "PAUSE_ACT kind=pause",
        "Pause / End the day": "PAUSE_ACT kind=day",
        "Open Cortex": "goes to MainWindow* today",
        "Settings…": "goes to MainWindow* settings general",
        "Quit Cortex": "remedy quit",
    },
    "the menu, paused": {
        "Paused until 16:32.": "goes to MainWindow* today",
        "Resume": "PAUSE_ACT kind=resume",
        "End the day": "PAUSE_ACT kind=day",
    },
    "the menu, quiet": {
        "Pause / 15 min": "PAUSE_ACT kind=pause minutes=15",
        "Pause / 1 hour": "PAUSE_ACT kind=pause minutes=60",
        "Pause / Until I say": "PAUSE_ACT kind=pause",
        "Pause / End the day": "PAUSE_ACT kind=day",
        "Speak again": "PAUSE_ACT kind=resume",
    },
    "the menu, with a card": {
        "Show the suggestion": "goes to MainWindow SuggestionCard* today",
        "Pause / 15 min": "PAUSE_ACT kind=pause minutes=15",
        "Pause / 1 hour": "PAUSE_ACT kind=pause minutes=60",
        "Pause / Until I say": "PAUSE_ACT kind=pause",
        "Pause / End the day": "PAUSE_ACT kind=day",
    },
    "the menu, stopped": {
        "Cortex has stopped.": "goes to MainWindow* today",
        "Start Cortex": "remedy start",
        "Show the log": "remedy log",
    },
    "Today": {
        "finish the failing parser test": "asks",
        "a stretch (It was hard going)": "asks",
        "a stretch (It was easy)": "asks",
        "a stretch (It wasn’t or It was hard going)": "asks",
        "Mac Studio, Continue here": "PICK_UP_ACT ids=['file', 'paper', 'talk']",
        "test_parser.py, line 212, Mac Studio": "PICK_UP_ACT ids=['file']",
        "Time, Clocks, and the Ordering of Events in a Distributed System, page 8 of 24": (
            "PICK_UP_ACT ids=['paper']"
        ),
        "A practical guide to distributed tracing, 29 min left": "PICK_UP_ACT ids=['talk']",
        "Pause": "asks",
        "End the day": "PAUSE_ACT kind=day",
        "finish the failing parser test / write chapter two": "GOAL_SET title=write chapter two",
        "finish the failing parser test / answer the reviewers": (
            "GOAL_SET title=answer the reviewers"
        ),
        "finish the failing parser test / Set the goal": "as before",
        "finish the failing parser test / No goal": "GOAL_SET",
        "finish the failing parser test / Never mind": "as before",
        "finish the failing parser test / What are you working on? (written)": (
            "GOAL_SET title=Fix the parser"
        ),
        "a stretch (It was hard going) / It was hard going": (
            "SAID_ACT word=hard start=1797924720000 end=1797930900000"
        ),
        "a stretch (It was hard going) / Never mind": "as before",
        "a stretch (It was easy) / It was easy": (
            "SAID_ACT word=easy start=1797925260000 end=1797926880000"
        ),
        "a stretch (It was easy) / Never mind": "as before",
        "a stretch (It wasn’t or It was hard going) / It wasn’t": (
            "SAID_ACT word=not one thing start=1797927240000 end=1797930480000"
        ),
        "a stretch (It wasn’t or It was hard going) / It was hard going": (
            "SAID_ACT word=hard start=1797927240000 end=1797930480000"
        ),
        "a stretch (It wasn’t or It was hard going) / Never mind": "as before",
        "Pause / 15 min": "PAUSE_ACT kind=pause minutes=15",
        "Pause / 1 hour": "PAUSE_ACT kind=pause minutes=60",
        "Pause / Until I say": "PAUSE_ACT kind=pause",
        "Pause / Never mind": "as before",
    },
    "Today, the first minutes": {
        "What are you working on?": "asks",
        "What are you working on? / finish the failing parser test": (
            "GOAL_SET title=finish the failing parser test"
        ),
        "What are you working on? / write chapter two": "GOAL_SET title=write chapter two",
        "What are you working on? / answer the reviewers": "GOAL_SET title=answer the reviewers",
        "What are you working on? / What are you working on? (written)": (
            "GOAL_SET title=Fix the parser"
        ),
        "What are you working on? / Set the goal": "as before",
        "What are you working on? / Never mind": "as before",
    },
    "Today, no goal": {
        "Set a goal": "asks",
        "Set a goal / finish the failing parser test": (
            "GOAL_SET title=finish the failing parser test"
        ),
        "Set a goal / write chapter two": "GOAL_SET title=write chapter two",
        "Set a goal / answer the reviewers": "GOAL_SET title=answer the reviewers",
        "Set a goal / What are you working on? (written)": "GOAL_SET title=Fix the parser",
        "Set a goal / Set the goal": "as before",
        "Set a goal / Never mind": "as before",
    },
    "Today, quiet": {
        "Speak again": "PAUSE_ACT kind=resume",
    },
    "Today, nothing connected": {
        "Connect a browser or editor": "goes to MainWindow* settings programs",
    },
    "Today, paused": {
        "Resume": "PAUSE_ACT kind=resume",
    },
    "Today, in the evening": {
        "a stretch (It was hard going)": "asks",
        "a stretch (It was easy)": "asks",
        "a stretch (It wasn’t or It was hard going)": "asks",
        "parser.py, line 88, Begin tomorrow here": "PICK_UP_ACT ids=['file'] tomorrow=True",
        "Resume": "PAUSE_ACT kind=resume",
        "Quit Cortex": "remedy quit",
        "a stretch (It was hard going) / It was hard going": (
            "SAID_ACT word=hard start=1797924720000 end=1797930900000"
        ),
        "a stretch (It was hard going) / Never mind": "as before",
        "a stretch (It was easy) / It was easy": (
            "SAID_ACT word=easy start=1797925260000 end=1797926880000"
        ),
        "a stretch (It was easy) / Never mind": "as before",
        "a stretch (It wasn’t or It was hard going) / It wasn’t": (
            "SAID_ACT word=not one thing start=1797927240000 end=1797930480000"
        ),
        "a stretch (It wasn’t or It was hard going) / It was hard going": (
            "SAID_ACT word=hard start=1797927240000 end=1797930480000"
        ),
        "a stretch (It wasn’t or It was hard going) / Never mind": "as before",
    },
    "Today, stopped": {
        "Start Cortex": "remedy start",
        "Show the log": "remedy log",
        "Quit Cortex": "remedy quit",
    },
    "Today, a file that is damaged": {
        "Show in Finder": "remedy show",
        "Start with an empty one": "asks",
        "Quit Cortex": "remedy quit",
        "Start with an empty one / Put the old one aside": "remedy anew",
        "Start with an empty one / Never mind": "as before",
    },
    "Days": {
        "Today, 22 Dec": "goes to MainWindow* days 2026-12-22; REQUEST_SESSIONS day=2026-12-22",
        "Monday, 21 Dec": "goes to MainWindow* days 2026-12-21; REQUEST_SESSIONS day=2026-12-21",
        "Friday, 18 Dec": "goes to MainWindow* days 2026-12-18; REQUEST_SESSIONS day=2026-12-18",
        "Thursday, 17 Dec": "goes to MainWindow* days 2026-12-17; REQUEST_SESSIONS day=2026-12-17",
        "Export": "asks",
        "Export / For a spreadsheet, CSV": "REQUEST_DAYS",
        "Export / For a program, JSON": "REQUEST_DAYS",
        "Export / Never mind": "as before",
    },
    "Days, that nobody could read": {
        "Try again": "REQUEST_DAYS",
    },
    "Days, one of them": {
        "All days": "goes to MainWindow* days",
        "a stretch (It was hard going)": "asks",
        "a stretch (It was hard going) / It was hard going": (
            "SAID_ACT word=hard start=1797838800000 end=1797849000000"
        ),
        "a stretch (It was hard going) / Never mind": "as before",
        "Erase this day": "asks",
        "Erase this day / Erase it": "REQUEST_DAYS; erase_a_day 2026-12-21",
        "Erase this day / Never mind": "as before",
    },
    "Settings": {
        "General": IN_VAIN,
        "Interruptions": "goes to MainWindow* settings interruptions",
        "Your Macs": "goes to MainWindow* settings macs",
        "Browser and editor": "goes to MainWindow* settings programs",
        "Focus and strain": "goes to MainWindow* settings focus",
        "Camera": "goes to MainWindow* settings camera",
        "Claude": "goes to MainWindow* settings claude; REQUEST_WENT",
        "Privacy": "goes to MainWindow* settings privacy",
        "Diagnostics": "goes to MainWindow* settings diagnostics",
        "Open at login": "at login: True",
        "Your day on new tabs": "SETTINGS_SYNC new_tab_page=False",
        "Size, Normal": "asks",
        "Size, Normal / Normal, chosen": "keeps size Normal",
        "Size, Normal / Larger": "keeps size Larger",
        "Size, Normal / Largest": "keeps size Largest",
        "Size, Normal / Never mind": "as before",
    },
    "Settings, stopped": {
        "Start Cortex": "remedy start",
        "Show the log": "remedy log",
    },
    "Interruptions": {
        "Suggestions": "SETTINGS_SYNC suggestions=False",
        "How often, 2 an hour": "asks",
        "Monday, 9 to 10": "SETTINGS_SYNC quiet_hours=monday=((9, 10),)",
        "Offer a break, Regularly": "asks",
        "After, 50 min": "asks",
        "The same error": "SETTINGS_SYNC reasons_off=('same error',)",
        "A hard problem": "SETTINGS_SYNC reasons_off=('hard problem',)",
        "Videos and social sites": "SETTINGS_SYNC reasons_off=('adrift',)",
        "Many pages": "SETTINGS_SYNC reasons_off=('scattered',)",
        "How often, 2 an hour / 1 an hour": "SETTINGS_SYNC suggestions_an_hour=1",
        "How often, 2 an hour / 2 an hour, chosen": "as before",
        "How often, 2 an hour / 4 an hour": "SETTINGS_SYNC suggestions_an_hour=4",
        "How often, 2 an hour / 6 an hour": "SETTINGS_SYNC suggestions_an_hour=6",
        "How often, 2 an hour / Never mind": "as before",
        "Offer a break, Regularly / Now and then": "SETTINGS_SYNC offer_breaks=now and then",
        "Offer a break, Regularly / Regularly, chosen": "as before",
        "Offer a break, Regularly / Not at all": "SETTINGS_SYNC offer_breaks=never",
        "Offer a break, Regularly / Never mind": "as before",
        "After, 50 min / 25 min": "SETTINGS_SYNC break_after_minutes=25",
        "After, 50 min / 50 min, chosen": "as before",
        "After, 50 min / 1 h 30 min": "SETTINGS_SYNC break_after_minutes=90",
        "After, 50 min / 2 h": "SETTINGS_SYNC break_after_minutes=120",
        "After, 50 min / Never mind": "as before",
    },
    "Interruptions, some hours": {
        "Monday, 9 to 10, quiet": "SETTINGS_SYNC quiet_hours=monday=((10, 11),)",
        "Quiet hours, Clear": "SETTINGS_SYNC quiet_hours=",
    },
    "Interruptions, silent about two": {
        "Offer a break, Now and then": "asks",
        "Offer a break, Speak again": "SPEAK_ACT reason=break",
        "Videos and social sites, Speak again": "SPEAK_ACT reason=adrift",
        "Offer a break, Now and then / Now and then, chosen": "as before",
        "Offer a break, Now and then / Regularly": "SETTINGS_SYNC offer_breaks=every",
        "Offer a break, Now and then / Not at all": "SETTINGS_SYNC offer_breaks=never",
        "Offer a break, Now and then / Never mind": "as before",
    },
    "Your Macs": {
        "MacBook Pro, Rename": "asks",
        "Mac Studio, Unlink": "asks",
        "Link another Mac": "press_about_macs ShowCode(relay='')",
        "Your day and its totals": "press_about_macs Share(what='day', on=False)",
        "Goals": "press_about_macs Share(what='goals', on=False)",
        "Open tabs and file, so you can carry on elsewhere": (
            "press_about_macs Share(what='workspace', on=True)"
        ),
        "Go on suggesting while the others can’t be reached": (
            "press_about_macs SpeakApart(on=True)"
        ),
        "Stop linking this Mac": "asks",
        "MacBook Pro, Rename / Name of this Mac (written)": "press_about_macs Rename(label='Desk')",
        "Mac Studio, Unlink / Unlink it": "press_about_macs Unlink(mac='studio')",
        "Mac Studio, Unlink / Never mind": "as before",
        "Stop linking this Mac / Stop linking": "press_about_macs Leave()",
        "Stop linking this Mac / Never mind": "as before",
    },
    "Your Macs, one": {
        "Enter a code": "asks",
        "Enter a code / Code (written)": "press_about_macs UseCode(relay='relay.example.org')",
        "Enter a code / Link this Mac": "is shown",
        "Enter a code / Never mind": "as before",
        "Enter a code / Your day and its totals": "press_about_macs Share(what='day', on=False)",
        "Enter a code / Goals": "press_about_macs Share(what='goals', on=False)",
        "Enter a code / Open tabs and file, so you can carry on elsewhere": (
            "press_about_macs Share(what='workspace', on=True)"
        ),
    },
    "Your Macs, a code": {
        "Copy": "copies relay.example.org/K7QM-2XPD-9RTW-4HNB",
        "Stop showing it": "press_about_macs HideCode()",
    },
    "Your Macs, somebody at the door": {
        "Let it in": "press_about_macs LetIn(yes=True)",
        "Turn it away": "press_about_macs LetIn(yes=False)",
    },
    "Your Macs, clocks": {
        "Open Date & Time": "show_the_clock",
    },
    "Browser and editor": {
        "Chrome, Connect": (
            "connects Chrome; copies browser_extension_chrome; opens the extensions of Chrome"
        ),
        "VS Code, Connect": "connects VS Code",
    },
    "Focus and strain": {
        "Estimate focus and strain": "SETTINGS_SYNC keyboard_and_mouse=False",
        "Ask me how it was": "SETTINGS_SYNC ask_how_it_was=True",
        "How was the last half hour?, Easy": "SAID_ACT word=easy",
        "How was the last half hour?, As usual": "SAID_ACT word=usual",
        "How was the last half hour?, Hard going": "SAID_ACT word=hard",
        "Erase what it knows": "asks",
        "Erase what it knows / Erase it": "FORGET_FOCUS",
        "Erase what it knows / Never mind": "as before",
    },
    "Focus and strain, said so": {
        "Take it back": "SAID_ACT word=hard take_back=True",
    },
    "Focus and strain, two are silent": {
        (
            "Chrome and VS Code aren’t connected, so Cortex can’t tell what you were with there, "
            "Connect them"
        ): "goes to MainWindow* settings programs",
    },
    "Camera": {
        "Look while I work": "SETTINGS_SYNC look_at_work=True",
        "Check that you’re there": "SETTINGS_SYNC look_if_there=True",
        "Look for a minute": "CAMERA_ACT what=look on=True",
    },
    "Camera, two of them": {
        "Camera, MacBook Pro Camera": "asks",
        "Camera, MacBook Pro Camera / MacBook Pro Camera, chosen": "SETTINGS_SYNC camera=built-in",
        "Camera, MacBook Pro Camera / Studio Display Camera": "SETTINGS_SYNC camera=desk",
        "Camera, MacBook Pro Camera / Never mind": "as before",
    },
    "Camera, forbidden": {
        "Open System Settings": "show_camera_access",
    },
    "Camera, while they work": {
        "Look while I work": "SETTINGS_SYNC look_at_work=False",
    },
    "Claude": {
        "Let Claude write": "SETTINGS_SYNC claude=False; REQUEST_WENT",
        "Through, Anthropic": "asks",
        "Key (written)": "SETTINGS_SYNC new_key; REQUEST_WENT; REQUEST_CLAUDE",
        "Limit, $1.50": "asks",
        "The code in sight": "SETTINGS_SYNC claude_code=True",
        "Go ahead, Read an example": "REQUEST_ACT act=show",
        "Through, Anthropic / Anthropic, chosen": "as before",
        "Through, Anthropic / Amazon Bedrock": (
            "SETTINGS_SYNC claude_through=bedrock; REQUEST_WENT; REQUEST_CLAUDE"
        ),
        "Through, Anthropic / Google Vertex AI": (
            "SETTINGS_SYNC claude_through=vertex; REQUEST_WENT; REQUEST_CLAUDE"
        ),
        "Through, Anthropic / Never mind": "as before",
        "Limit, $1.50 / $0.50": "SETTINGS_SYNC dollars_a_day=0.5",
        "Limit, $1.50 / $1.50, chosen": "as before",
        "Limit, $1.50 / $5": "SETTINGS_SYNC dollars_a_day=5.0",
        "Limit, $1.50 / $20": "SETTINGS_SYNC dollars_a_day=20.0",
        "Limit, $1.50 / None": "SETTINGS_SYNC dollars_a_day=None",
        "Limit, $1.50 / Never mind": "as before",
    },
    "Claude, asked beforehand": {
        "Show me each request, Show me again": "SETTINGS_SYNC claude_ahead=None",
    },
    "Claude, an example": {
        "The code in sight": "SETTINGS_SYNC claude_code=True",
        "Read their rules": RULES,
        "Go ahead": "REQUEST_ACT act=go ahead id=ask_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "Back": "REQUEST_ACT act=close; REQUEST_WENT; REQUEST_CLAUDE",
    },
    "Claude, what went": {
        "The same error for eight minutes, Read it": "asks",
        "Back": "REQUEST_WENT; REQUEST_CLAUDE",
        "Erase it": "asks",
        (
            "The same error for eight minutes, Read it / The same error for eight minutes, Put it away"
        ): "as before",
        "Erase it / Erase all of it": "REQUEST_WENT forget",
        "Erase it / Never mind": "as before",
    },
    "Claude, off": {
        "Let Claude write": (
            "SETTINGS_SYNC claude_terms=context-disclosure-v1; SETTINGS_SYNC claude=True; "
            "REQUEST_WENT; REQUEST_CLAUDE"
        ),
    },
    "Privacy": {
        "Claude, Claude’s page": "goes to MainWindow* settings claude; REQUEST_WENT",
        "Your other Macs, Your Macs": "goes to MainWindow* settings macs",
        "A copy for yourself, Save a copy": "save_copy a file",
        "Erase everything": "asks",
        "The key of browser and editor, Make a new one": "make_another_key",
        "Erase everything / Erase it on this Mac": "erase_everything everywhere=False",
        "Erase everything / Erase it on all my Macs": "erase_everything everywhere=True",
        "Erase everything / Never mind": "as before",
    },
    "Diagnostics": {
        "Write more into the log": "SETTINGS_SYNC verbose=True",
        "Report a problem": "asks",
        "Copy a report": f"copies Cortex {VERSION}",
        "Show the log": "show_log",
        "Licences": "show_licences",
        "Report a problem / Open the form": (
            "show_page https://github.com/StevenWang-CY/cortex/issues/new?template=bug_report.yml; "
            f"copies Cortex {VERSION}"
        ),
        "Report a problem / Never mind": "as before",
    },
    "the first day, What it does": {
        "What it does": IN_VAIN,
        "Focus and strain": "goes to SetupWindow* Focus and strain",
        "Claude": "goes to SetupWindow* Claude",
        "Browser and editor": "goes to SetupWindow* Browser and editor",
        "Another Mac": "goes to SetupWindow* Another Mac",
        "Begin": "goes to SetupWindow* Focus and strain",
    },
    "the first day, Focus and strain": {
        "Estimate focus and strain": "SETTINGS_SYNC keyboard_and_mouse=False",
        "Go on": "goes to SetupWindow* Browser and editor",
    },
    "the first day, Browser and editor": {
        "Chrome, Connect": (
            "connects Chrome; copies browser_extension_chrome; opens the extensions of Chrome"
        ),
        "VS Code, Connect": "connects VS Code",
        "Go on": "goes to SetupWindow* Claude",
    },
    "the first day, Claude": {
        "Key (written)": (
            "SETTINGS_SYNC claude_terms=context-disclosure-v1; SETTINGS_SYNC claude=True; "
            "SETTINGS_SYNC new_key"
        ),
        "Go on without it": "goes to SetupWindow* Another Mac",
    },
    "the first day, Another Mac": {
        "Link another Mac": "goes to MainWindow* settings macs",
        "Show my day": "goes to MainWindow* today",
    },
    "a card": {
        "open re.match in the Python docs, docs.python.org, Open it": (
            "SUGGESTION_ACT id=int_example act=do step_ids=['docs']"
        ),
        "Not now": "goes to nowhere; SUGGESTION_ACT id=int_example act=not_now step_ids=['docs']",
        "Why this?": "asks",
        "Why this? / Why this?, expanded": "as before",
    },
    "a card, and Claude": {
        "Ask Claude": "SUGGESTION_ACT id=int_example act=ask step_ids=['docs']",
    },
    "a card, two steps": {
        (
            "open re.match in the Python docs, docs.python.org, and show parser.py, line 88, VS "
            "Code, Do both"
        ): "SUGGESTION_ACT id=int_example act=do step_ids=['docs', 'file']",
    },
    "a card, done": {
        (
            "re.match in the Python docs, docs.python.org, and parser.py, line 88, VS Code, Undo "
            "both"
        ): "SUGGESTION_ACT id=int_example act=undo step_ids=['docs', 'file']",
        "Got it": (
            "goes to nowhere; SUGGESTION_ACT id=int_example act=close step_ids=['docs', 'file']"
        ),
    },
    "a card, not taken back": {
        "parser.py, line 88, VS Code, Try again": (
            "SUGGESTION_ACT id=int_example act=undo step_ids=['docs', 'file']"
        ),
    },
    "a card, a break": {
        "Take ten minutes": "SUGGESTION_ACT id=break act=do",
        "Breathe for five": "goes to nowhere; SUGGESTION_ACT id=break act=breathe",
    },
    "a request": {
        "The code in sight": "SETTINGS_SYNC claude_code=True",
        "Read their rules": RULES,
        "Send it once": "REQUEST_ACT act=send about=int_1 id=ask_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "Close": "goes to nowhere; REQUEST_ACT act=close about=int_1",
    },
    "a question": {
        "How was the last half hour?, Easy": (
            "goes to nowhere; SAID_ACT word=easy start=1797947880000 end=1797949680000"
        ),
        "How was the last half hour?, As usual": (
            "goes to nowhere; SAID_ACT word=usual start=1797947880000 end=1797949680000"
        ),
        "How was the last half hour?, Hard going": (
            "goes to nowhere; SAID_ACT word=hard start=1797947880000 end=1797949680000"
        ),
        "Not now": "goes to nowhere",
    },
    "a break": {
        "With a sound": "keeps breathe_with_sound True; a breath to be heard",
        "With the camera": "CAMERA_ACT what=breath on=True; keeps breathe_with_camera True",
        "Stop, Esc": "goes to nowhere",
    },
}


def _first_presses(place: str) -> set[str]:
    return {way.split(" / ")[0] for way in PRESSES.get(place, ())}


@pytest.mark.parametrize("place", PLACES)
def test_whatever_is_pressed_is_heard_by_whom_it_is_for(
    place: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stillness: None
) -> None:
    """Without movement: a card that has only just begun to come is gone at once, and one that is there
    takes a moment for it. Which of the two it was went by how fast the Mac is."""

    (scene, like), is_first = PLACES[place], place.startswith("the first day")

    def make() -> tuple[Hand, View]:
        hand = Hand(monkeypatch, tmp_path, first=is_first)
        return hand, scene(hand)

    # On the first day one stop leads to the next, and each of them has a place of its own here.
    found = everything(make, but=_first_presses(like), deep=1 if is_first else 2)
    assert found == PRESSES[place]


def test_the_table_has_every_place() -> None:
    assert list(PRESSES) == list(PLACES)
    in_vain = {f"{place}: {way}" for place, ways in PRESSES.items() for way, what in ways.items() if what == IN_VAIN}
    assert in_vain == {"Settings: General", "the first day, What it does: What it does"}, "somebody is there already"


# -- and what cannot be pressed -------------------------------------------------

OF_THEMSELVES = {"back", "settled"}
"""What a page says of itself: somebody has come to it, or its parts have found their places. Whom
that does not concern does not listen."""


def test_every_signal_of_every_window_has_somebody_who_listens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hand = Hand(monkeypatch, tmp_path, first=True)
    hand.windows.show()
    hand.windows.build_all()
    windows, main = hand.windows, hand.windows.main
    pages = main.settings._pages
    joined = [
        *windows.built, windows.menu, main.today, main.days, main.settings,
        *(pages.widget(index) for index in range(pages.count())),
    ]
    assert not {
        f"{type(one).__name__}.{name}" for one in joined if one is not None
        for name, many in listeners(one).items() if not many and name not in OF_THEMSELVES
    }

    # And of their parts, down to the smallest, each signal has some use somewhere.
    used: dict[str, int] = {}
    for window in (*windows.built, windows.menu):
        assert window is not None
        for part in (window, *window.findChildren(QObject)):
            for name, many in listeners(part).items():
                of = next(one for one in type(part).__mro__ if name in vars(one))
                used[f"{of.__name__}.{name}"] = used.get(f"{of.__name__}.{name}", 0) + many
    assert len(used) > 80 and not [name for name, many in used.items() if not many]
