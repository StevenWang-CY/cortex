"""The keys of a linked Mac, and how it is found out that what is here is not its own."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.utils import hardware, secrets
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link import vault
from cortex.link.envelope import Identity, Keyring
from cortex.link.vault import Keychain, Keys, Mark, Vault
from cortex.tests.support.linked import Pocket


@pytest.fixture
def keys() -> Keys:
    return Keys(Identity.create(), Keyring.create())


def at(pocket: Pocket, number: str = "A") -> Vault:
    return Vault(pocket, number=lambda: number)


async def test_what_was_kept_is_there(keys: Keys) -> None:
    pocket = Pocket()
    await at(pocket).keep(keys)
    assert await at(pocket).keys(keys.identity.mac) == keys


async def test_there_are_three_answers_and_none_is_another(keys: Keys) -> None:
    pocket = Pocket()
    mac = keys.identity.mac
    assert await at(pocket).keys(mac) == "gone"
    await at(pocket).keep(keys)
    assert await at(pocket).keys("0" * 32) == "gone", "those of another link are none"
    pocket.silent = True
    assert await at(pocket).keys(mac) == "silent"


async def test_a_silent_keychain_is_worth_another_question_once_nobody_is_bothered_by_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, answered = ["open"], set[str]()

    def refuses(service: str, name: str) -> str | None:
        raise KeychainSilent("the person has refused")

    monkeypatch.setattr(secrets, "read", refuses)
    monkeypatch.setattr(secrets, "has_answered", lambda service, name: name in answered)
    monkeypatch.setattr(vault.keychain, "state", lambda: state[0])
    there = Vault(Keychain(), number=lambda: "A")
    assert await there.keys("0" * 32) == "silent" and not there.says_more_now()
    # The person was asked, and has answered by now.
    answered.add("door key")
    assert there.says_more_now()
    # Or it was locked, and somebody has opened it.
    answered.clear()
    state[0] = "locked"
    assert await there.keys("0" * 32) == "silent" and not there.says_more_now()
    state[0] = "open"
    assert there.says_more_now()
    assert await there.keys("0" * 32) == "silent"
    assert not there.says_more_now(), "they have said no, and nobody asks them again and again"


async def test_the_same_keys_on_another_computer_are_a_copy(keys: Keys) -> None:
    pocket = Pocket()
    await at(pocket, "A").keep(keys)
    assert await at(pocket, "B").keys(keys.identity.mac) == "a copy"
    # If nobody can tell which computer it is, that is no reason to stop.
    assert await at(pocket, "").keys(keys.identity.mac) == keys
    await at(pocket, "").keep(keys)
    assert await at(pocket, "B").keys(keys.identity.mac) == keys


async def test_nobody_can_read_the_number_of_the_computer_in_there(keys: Keys) -> None:
    pocket = Pocket()
    await at(pocket, "564D-1234-ABCD").keep(keys)
    assert "564D" not in json.dumps(pocket.kept)


@pytest.mark.parametrize("item", ["", "[]", "{}", '{"identity": {}, "keys": {}, "computer": ""}', "x"])
async def test_an_item_that_makes_no_sense_is_none(keys: Keys, item: str) -> None:
    pocket = Pocket()
    pocket.kept["this Mac"] = item
    assert await at(pocket).keys(keys.identity.mac) == "gone"


async def test_keys_that_are_not_there_afterwards_were_not_kept(keys: Keys) -> None:
    class Forgetful(Pocket):
        def keep(self, name: str, secret: str) -> None:
            super().keep(name, "something an earlier try has put there only now")

    with pytest.raises(KeychainSilent):
        await at(Forgetful()).keep(keys)


async def test_the_door_key_is_an_item_of_its_own(keys: Keys) -> None:
    pocket = Pocket()
    await at(pocket).keep(keys)
    before = pocket.kept["this Mac"]
    for door in ("the first key of the relay", "the second key of the relay"):
        await at(pocket).keep_door(door)
        assert await at(pocket).door() == door
    assert pocket.kept["this Mac"] == before, "these are written once"
    await at(pocket).forget()
    assert pocket.kept == {}


def test_the_keychain_of_the_person_is_asked_under_one_name(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[Any, ...]] = []
    for name in ("read", "keep", "forget"):
        monkeypatch.setattr(secrets, name, lambda *what, name=name: asked.append((name, *what)))
    keychain = Keychain()
    keychain.read("door key")
    keychain.keep("door key", "secret")
    keychain.forget("door key")
    assert asked == [
        ("read", "cortex.link", "door key"), ("keep", "cortex.link", "door key", "secret"),
        ("forget", "cortex.link", "door key"),
    ]  # fmt: skip


# -- the mark ---------------------------------------------------------------------------


def test_the_mark_is_empty_and_written_once(tmp_path: Path) -> None:
    left_out: list[Path] = []
    mark = Mark(tmp_path / "linked-here", left_out.append)
    assert not mark.is_there()
    mark.set()
    written = (tmp_path / "linked-here").stat()
    assert written.st_size == 0 and written.st_mode & 0o777 == 0o600
    mark.set()
    assert (tmp_path / "linked-here").stat() == written, "a new file would be in the next backup"
    assert left_out == [tmp_path / "linked-here"]
    mark.remove()
    mark.remove()
    assert not mark.is_there()


def test_time_machine_is_asked_to_leave_out_this_file_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(vault.subprocess, "run", lambda command, **_: ran.append(command))
    Mark(tmp_path / "linked-here").set()
    assert ran == [["/usr/bin/tmutil", "addexclusion", str(tmp_path / "linked-here")]]


def test_a_mac_without_time_machine_can_be_linked_all_the_same(tmp_path: Path) -> None:
    def fails(path: Path) -> None:
        raise subprocess.TimeoutExpired("tmutil", 10)

    mark = Mark(tmp_path / "linked-here", fails)
    mark.set()
    assert mark.is_there()


# -- which computer this is --------------------------------------------------------------


def test_a_computer_has_a_number_that_stays() -> None:
    assert hardware.number() == hardware.number()


def test_it_says_what_people_would_call_it(monkeypatch: pytest.MonkeyPatch) -> None:
    told = {"SPHardwareDataType": [{"machine_name": "Mac Studio", "chip_type": "Apple M2 Max"}]}

    def answers(command: list[str], **_: Any) -> Any:
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(told).encode())

    monkeypatch.setattr(hardware.subprocess, "run", answers)
    assert hardware.computer() == hardware.Computer("Mac Studio", "Apple M2 Max")


def test_without_an_answer_it_is_what_its_maker_calls_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def hangs(command: list[str], **_: Any) -> Any:
        raise subprocess.TimeoutExpired(command, 10)

    monkeypatch.setattr(hardware.subprocess, "run", hangs)
    found = hardware.computer()
    assert found.name and not found.chip
