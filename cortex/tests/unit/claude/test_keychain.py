"""The Keychain is asked for so long and no longer, and its silence is never taken for "none"."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

import pytest

from cortex.libs.utils import secrets
from cortex.libs.utils.secrets import KeychainSilent


class Drawer:
    """Stands in for the Keychain of macOS."""

    kept: ClassVar[dict[tuple[str, str], str]] = {}
    before: ClassVar[Any] = None
    """Happens before each answer."""

    def _wait(self) -> None:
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
    yield Drawer
    # Whoever is still asking has to find this one, and not the one of this Mac.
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
def test_in_a_home_without_a_keychain_nothing_is_written(tmp_path: Path, sign: str | None) -> None:
    """macOS would ask whoever sits at this Mac whether to begin again without any password."""

    (tmp_path / "Library" / "Keychains" / "login.keychain-db").unlink()
    if sign is None:
        Drawer.kept["cortex.test", "a"] = "one"
        with pytest.raises(KeychainSilent, match="^FileNotFoundError$"):
            secrets.keep("cortex.test", "a", "two")
        assert not secrets.set_password_safe("cortex.test", "a", "two")
        secrets.forget("cortex.test", "a")
        assert Drawer.kept == {("cortex.test", "a"): "one"}
    else:
        (tmp_path / "Library" / "Preferences").mkdir()
        (tmp_path / "Library" / sign).touch()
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


def test_the_older_names_say_none_and_no_to_silence(drawer: type[Drawer]) -> None:
    assert secrets.set_password_safe("cortex.test", "a", "one", timeout=1)
    assert secrets.get_password_safe("cortex.test", "a", timeout=1) == "one"

    def refuses() -> None:
        raise RuntimeError("locked")

    drawer.before = refuses
    assert secrets.get_password_safe("cortex.test", "a") is None
    assert secrets.set_password_safe("cortex.test", "a", "two") is False
