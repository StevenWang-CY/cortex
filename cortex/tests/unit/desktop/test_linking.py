"""What is typed to link a Mac."""

from __future__ import annotations

from typing import get_args

import pytest

from cortex.apps.desktop_shell.views.settings.linking import (
    SHORTEST_KEY,
    GiveKey,
    MacsPress,
    ShowCode,
    UseCode,
    door_key,
    relay_address,
    use_code,
)
from cortex.link import server


@pytest.mark.parametrize(("typed", "address"), [
    ("relay.example.org", "relay.example.org"),
    ("  wss://Relay.Example.org/ ", "relay.example.org"),
    ("https://relay.example.org:9474", "relay.example.org:9474"),
    ("relay.example.org:443", "relay.example.org"),
    ("localhost:9474", "localhost:9474"),
    ("127.0.0.1:9474", "127.0.0.1:9474"),
    ("relay.home-lab.ts.net", "relay.home-lab.ts.net"),
    ("中继.example.org", "xn--fiqv10j.example.org"),
    # As it stands at the end of "Connected through relay.example.org."
    ("relay.example.org.", "relay.example.org"),
    ("relay.example.org.:9474", "relay.example.org:9474"),
])
def test_an_address_is_taken_however_it_is_written(typed: str, address: str) -> None:
    assert relay_address(typed) == address


@pytest.mark.parametrize(("typed", "says"), [
    ("", "Which relay?"),
    ("my relay at home", "not an address"),
    ("relay", "not an address"),
    ("relay..org", "not an address"),
    ("-relay.org", "not an address"),
    ("relay.example.org:99999", "not an address"),
    ("me:secret@relay.example.org", "not an address"),
    ("relay.example.org?key=1", "not an address"),
    ("wss://", "not an address"),
    ("http://relay.example.org", "has to be sealed"),
    ("ws://relay.example.org", "has to be sealed"),
    ("relay.example.org/K7QM-2XPD-9RTW-4HNB", "Enter a code"),
])
def test_anything_else_is_answered_in_a_sentence(typed: str, says: str) -> None:
    with pytest.raises(ValueError, match=says) as told:
        relay_address(typed)
    assert str(told.value)[-1] in ".”" and str(told.value)[0].isupper()


def test_a_door_key_is_what_the_relay_takes_for_one() -> None:
    assert SHORTEST_KEY == server.SHORTEST_KEY
    assert door_key("  correct horse battery \n") == "correct horse battery"
    for typed in ("", "short", "x" * 15, "schlüssel mit umlaut", "one line\nand another one"):
        with pytest.raises(ValueError, match="at least sixteen plain characters"):
            door_key(typed)


@pytest.mark.parametrize("typed", [
    "relay.example.org/K7QM-2XPD-9RTW-4HNB",
    "wss://relay.example.org/k7qm2xpd9rtw4hnb",
    " Relay.Example.org / k7qm 2xpd 9rtw 4hnb\n",
    "relay.example.org/K7QM-2XPD-9RTW-4HNB.",
])
def test_the_code_and_its_relay_are_one_string(typed: str) -> None:
    assert use_code(typed) == UseCode("relay.example.org", "K7QM-2XPD-9RTW-4HNB")


def test_letters_that_look_alike_are_told_apart() -> None:
    assert use_code("relay.example.org/K7QM-2XPD-9RTW-OIL0").code == "K7QM-2XPD-9RTW-0110"


def test_without_the_address_the_relay_of_this_mac_is_meant_if_it_has_one() -> None:
    assert use_code("K7QM-2XPD-9RTW-4HNB", "relay.example.org").relay == "relay.example.org"
    with pytest.raises(ValueError, match="The line above the code belongs to it, too") as told:
        use_code("K7QM-2XPD-9RTW-4HNB")
    assert "K7QM" not in str(told.value) and "example" not in str(told.value), "nothing that looks like it"


@pytest.mark.parametrize("typed", ["", "relay.example.org", "relay.example.org/K7QM", "relay.example.org/" + "?" * 16])
def test_something_that_is_no_code_is_said_to_be_none(typed: str) -> None:
    with pytest.raises(ValueError, match="sixteen letters and digits"):
        use_code(typed)


def test_what_opens_a_door_is_not_in_the_picture_of_a_press() -> None:
    """A press may end up in a log, and people are asked for theirs."""

    presses = ShowCode("relay.example.org", "correct horse battery"), GiveKey("correct horse battery")
    code = UseCode("relay.example.org", "K7QM-2XPD-9RTW-4HNB")
    for press in (*presses, code):
        assert "horse" not in repr(press) and "K7QM" not in f"{press} {press!r}"
    assert "relay.example.org" in repr(code)
    assert presses[0] != ShowCode("relay.example.org", "another horse battery"), "but they are not the same"
    for kind in get_args(MacsPress) or MacsPress.__args__:
        secret = {name for name, one in kind.__dataclass_fields__.items() if not one.repr}
        assert secret == set(kind.__dataclass_fields__) & {"door_key", "code"}
