"""The Keychain is waited for so long and no longer, and its silence is never taken for "none". What
somebody has wished for last holds, and macOS asks them once."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any, ClassVar

import pytest

from cortex.libs.utils import keychain, secrets
from cortex.libs.utils.keychain import State
from cortex.libs.utils.secrets import KeychainSilent, NoKeychain


class Drawer:
    """Stands in for the Keychain of macOS."""

    kept: ClassVar[dict[tuple[str, str], str]] = {}
    before: ClassVar[Any] = None
    """Happens before each answer."""
    asked: ClassVar[int] = 0

    def _wait(self) -> None:
        Drawer.asked += 1
        if Drawer.before is not None:
            Drawer.before()

    def get_password(self, service: str, account: str) -> str | None:
        self._wait()
        return self.kept.get((service, account))

    def set_password(self, service: str, account: str, secret: str) -> None:
        self._wait()
        self.kept[service, account] = secret

    def delete_password(self, service: str, account: str) -> None:
        self._wait()
        if (service, account) not in self.kept:
            from keyring.backends.macOS import api
            from keyring.errors import PasswordDeleteError

            raise PasswordDeleteError("no") from api.NotFound(-25300, "Item not found")
        del self.kept[service, account]


class MacOS:
    """Answers the two questions about the Keychain itself, as the library of macOS does."""

    def __init__(self, default: int = 0, status: int = 0, bits: int = 7) -> None:
        self._default, self._status, self._bits = default, status, bits
        self.asked: list[str] = []

    def SecKeychainCopyDefault(self, found: Any) -> int:  # noqa: N802
        self.asked.append("which one")
        if not self._default:
            found._obj.value = 0xC0DE
        return self._default

    def SecKeychainGetStatus(self, keychain: Any, bits: Any) -> int:  # noqa: N802
        assert keychain.value == 0xC0DE
        self.asked.append("how it is")
        if not self._status:
            bits._obj.value = self._bits
        return self._status

    def CFRelease(self, keychain: Any) -> None:  # noqa: N802
        assert keychain.value == 0xC0DE
        self.asked.append("let go")


@pytest.fixture(autouse=True)
def macos(monkeypatch: pytest.MonkeyPatch) -> MacOS:
    """The one of this Mac is never asked here: every home in these tests is made up."""

    stand_in = MacOS()
    monkeypatch.setattr(keychain, "_security", lambda: stand_in)
    return stand_in


@pytest.fixture(autouse=True)
def drawer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[type[Drawer]]:
    from keyring.backends import macOS

    monkeypatch.setenv("HOME", str(tmp_path))
    usual = tmp_path / "Library" / "Keychains" / "login.keychain-db"
    usual.parent.mkdir(parents=True)
    usual.touch()
    monkeypatch.setattr(macOS, "Keyring", Drawer)
    monkeypatch.setattr(Drawer, "kept", {})
    monkeypatch.setattr(Drawer, "before", None)
    monkeypatch.setattr(Drawer, "asked", 0)
    monkeypatch.setattr(secrets, "_OPEN", {})
    yield Drawer
    # Whoever is still asking has to find this one, and not the one of this Mac.
    _nobody_asks()


class Dialog:
    """What macOS puts in front of the person, who takes their time over it."""

    def __init__(self, drawer: type[Drawer]) -> None:
        self._answered = threading.Event()
        self._refused = False
        drawer.before = self._ask

    def _ask(self) -> None:
        assert self._answered.wait(10)
        if self._refused:
            raise RuntimeError("the person has refused")

    def allow(self) -> None:
        self._answered.set()
        _nobody_asks()

    def refuse(self) -> None:
        self._refused = True
        self.allow()


def _nobody_asks() -> None:
    """Wait until whoever still asks has got an answer."""

    for asking in threading.enumerate():
        if asking.name == "cortex-keychain":
            asking.join(15)
            assert not asking.is_alive()


def test_what_is_kept_can_be_read_until_it_is_forgotten() -> None:
    assert secrets.read("cortex.test", "a") is None
    secrets.keep("cortex.test", "a", "one")
    secrets.keep("cortex.test", "a", "two")
    assert (secrets.read("cortex.test", "a"), secrets.read("cortex.test", "b")) == ("two", None)


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS has a Keychain to forget in")
def test_it_is_no_mistake_to_forget_what_is_not_there(drawer: type[Drawer]) -> None:
    secrets.keep("cortex.test", "a", "one")
    secrets.forget("cortex.test", "a")
    assert secrets.read("cortex.test", "a") is None
    secrets.forget("cortex.test", "a")

    def refuses() -> None:
        from keyring.errors import PasswordDeleteError

        raise PasswordDeleteError("the Keychain is locked")

    drawer.before = refuses
    with pytest.raises(KeychainSilent, match="^PasswordDeleteError$"):
        secrets.forget("cortex.test", "a")


@pytest.mark.parametrize("sign", [None, "Preferences/com.apple.security.plist"])
def test_in_a_home_without_a_keychain_nothing_is_written(
    tmp_path: Path, macos: MacOS, sign: str | None
) -> None:
    """macOS would ask whoever sits at this Mac whether to begin again without any password. Of such
    a home it is not even asked how things stand."""

    (tmp_path / "Library" / "Keychains" / "login.keychain-db").unlink()
    if sign is None:
        assert_nothing_is_written()
        assert macos.asked == []
    else:
        (tmp_path / "Library" / "Preferences").mkdir()
        (tmp_path / "Library" / sign).touch()
        secrets.keep("cortex.test", "a", "two")
        assert Drawer.kept == {("cortex.test", "a"): "two"}


def assert_nothing_is_written() -> None:
    Drawer.kept["cortex.test", "a"] = "one"
    asked = Drawer.asked
    with pytest.raises(NoKeychain):
        secrets.keep("cortex.test", "a", "two")
    secrets.forget("cortex.test", "a")
    assert Drawer.kept == {("cortex.test", "a"): "one"} and Drawer.asked == asked


@pytest.mark.parametrize(
    ("default", "status", "bits", "state"),
    [
        (0, 0, 7, "open"),
        (0, 0, 6, "locked"),
        (-25307, 0, 0, "none"),  # errSecNoDefaultKeychain
        (0, -25294, 0, "none"),  # errSecNoSuchKeychain: it is named, and its file is gone
        (-25291, 0, 0, "open"),  # errSecNotAvailable, and anything else that nobody can explain
        (0, -25295, 0, "open"),
    ],
)
def test_before_anything_is_written_macos_says_whether_there_is_one(
    monkeypatch: pytest.MonkeyPatch, default: int, status: int, bits: int, state: State
) -> None:
    """The login Keychain of an account can be gone, or be named and gone, while everything else of
    that home is as usual. With a locked one macOS asks for the password when something is written."""

    stand_in = MacOS(default, status, bits)
    monkeypatch.setattr(keychain, "_security", lambda: stand_in)
    assert keychain.state() == state
    found = ["how it is", "let go"] if not default else []
    assert stand_in.asked == ["which one", *found]
    if state == "none":
        assert_nothing_is_written()
    else:
        secrets.keep("cortex.test", "a", "two")
        assert Drawer.kept == {("cortex.test", "a"): "two"}


@pytest.mark.parametrize(
    "question",
    [
        lambda: secrets.read("cortex.test", "a", within=0.1),
        lambda: secrets.keep("cortex.test", "a", "a secret", within=0.1),
        lambda: secrets.forget("cortex.test", "a", within=0.1),
    ],
    ids=["read", "keep", "forget"],
)
def test_somebody_who_does_not_answer_the_question_of_macos_holds_nobody_up(
    drawer: type[Drawer], question: Any
) -> None:
    go_on = threading.Event()
    drawer.before = lambda: go_on.wait(10)
    began = time.monotonic()
    with pytest.raises(KeychainSilent, match="no answer within 0.1 seconds"):
        question()
    assert time.monotonic() - began < 3
    # The next question does not have to wait for the first one.
    drawer.before = None
    drawer.kept["cortex.test", "b"] = "there"
    assert secrets.read("cortex.test", "b", within=1) == "there"
    go_on.set()


# -- somebody who takes longer ----------------------------------------------


def test_an_answer_that_comes_too_late_is_there_for_whoever_reads_next(
    drawer: type[Drawer],
) -> None:
    """The person needs longer for the question of macOS than anybody waits here."""

    drawer.kept["cortex.test", "a"] = "one"
    dialog = Dialog(drawer)
    with pytest.raises(KeychainSilent):
        secrets.read("cortex.test", "a", within=0.05)
    dialog.allow()
    assert secrets.read("cortex.test", "a") == "one"
    assert drawer.asked == 1, "they have answered it once"
    drawer.kept["cortex.test", "a"] = "two"
    assert secrets.read("cortex.test", "a") == "two", "nobody has kept the first one"


def test_whoever_reads_meanwhile_waits_for_the_same_answer(drawer: type[Drawer]) -> None:
    drawer.kept["cortex.test", "a"] = "one"
    dialog = Dialog(drawer)
    found: list[str | None] = []
    reading = [
        threading.Thread(target=lambda: found.append(secrets.read("cortex.test", "a", within=9)))
        for _ in range(3)
    ]
    for one in reading:
        one.start()
    time.sleep(0.1)
    dialog.allow()
    for one in reading:
        one.join(5)
    assert (found, drawer.asked) == (["one"] * 3, 1)


def test_a_refusal_that_comes_too_late_is_there_for_whoever_reads_next(
    drawer: type[Drawer],
) -> None:
    """Whoever has just said no does not find the same question before them once more."""

    drawer.kept["cortex.test", "a"] = "one"
    dialog = Dialog(drawer)
    with pytest.raises(KeychainSilent):
        secrets.read("cortex.test", "a", within=0.05)
    dialog.refuse()
    with pytest.raises(KeychainSilent, match="^RuntimeError$"):
        secrets.read("cortex.test", "a")
    assert drawer.asked == 1
    drawer.before = None
    assert secrets.read("cortex.test", "a") == "one", "somebody has tried it once more"


@pytest.mark.parametrize("last", ["another one", None])
def test_what_somebody_has_wished_for_last_holds(drawer: type[Drawer], last: str | None) -> None:
    """The first wish is held up by the question of macOS. The person thinks better of it."""

    drawer.kept["cortex.test", "a"] = "an old one"
    dialog = Dialog(drawer)
    with pytest.raises(KeychainSilent):
        secrets.read("cortex.test", "a", within=0.05)
    with pytest.raises(KeychainSilent):
        secrets.keep("cortex.test", "a", "the wrong one", within=0.05)
    drawer.before = None
    with suppress(KeychainSilent):
        if last is None:
            secrets.forget("cortex.test", "a", within=0.05)
        else:
            secrets.keep("cortex.test", "a", last, within=0.05)
    dialog.allow()
    assert secrets.read("cortex.test", "a") == last
    assert Drawer.kept.get(("cortex.test", "a")) == last


def test_an_empty_secret_is_none(drawer: type[Drawer]) -> None:
    drawer.kept["cortex.test", "a"] = ""
    assert secrets.read("cortex.test", "a") is None


def test_one_that_refuses_is_not_empty_and_its_words_are_not_repeated(
    drawer: type[Drawer], caplog: pytest.LogCaptureFixture
) -> None:
    def refuses() -> None:
        raise RuntimeError("Can't get the password of somebody@example.org")

    drawer.before = refuses
    with caplog.at_level("DEBUG"), pytest.raises(KeychainSilent) as error:
        secrets.keep("cortex.test", "a", "a secret")
    assert str(error.value) == "RuntimeError"
    assert error.value.__context__ is None and error.value.__cause__ is None
    assert caplog.text == ""


def test_no_other_store_takes_its_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """The library can be told to keep passwords in a file instead."""

    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    secrets.keep("cortex.test", "a", "one")
    assert Drawer.kept == {("cortex.test", "a"): "one"}


def test_a_question_without_an_answer_does_not_keep_cortex_from_ending() -> None:
    code = (
        "import time\n"
        "from keyring.backends import macOS\n"
        "from cortex.libs.utils import secrets\n"
        "class Stuck:\n"
        "    def get_password(self, *_): time.sleep(30)\n"
        "macOS.Keyring = Stuck\n"
        "try: secrets.read('cortex.test', 'a', within=0.2)\n"
        "except secrets.KeychainSilent: print('silent')\n"
    )
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=25)
    assert (done.returncode, done.stdout) == (0, "silent\n"), done.stderr
    assert time.monotonic() - began < 15


def test_whoever_was_not_answered_in_time_can_see_when_the_answer_is_there(drawer: type[Drawer]) -> None:
    """And has not to ask again to find that out."""

    drawer.kept["cortex.test", "a"] = "one"
    assert not secrets.has_answered("cortex.test", "a"), "nobody has asked"
    dialog = Dialog(drawer)
    with pytest.raises(KeychainSilent):
        secrets.read("cortex.test", "a", within=0.05)
    assert not secrets.has_answered("cortex.test", "a")
    dialog.allow()
    assert secrets.has_answered("cortex.test", "a") and not secrets.has_answered("cortex.test", "b")
    assert secrets.read("cortex.test", "a") == "one" and drawer.asked == 1
    assert not secrets.has_answered("cortex.test", "a"), "it is given out once"
