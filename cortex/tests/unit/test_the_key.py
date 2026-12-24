"""The key of this Mac: made once, for this person's eyes alone, and compared exactly."""

from __future__ import annotations

import logging
import os
import stat
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.libs.auth import (
    auth_token_path,
    load_or_create_token,
    load_token_or_none,
    rotate_token,
    verify_token,
)

EXTERNAL = "e" * 64


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path / "a home" / "key"


def test_the_first_start_makes_it_and_the_next_one_finds_it(file: Path) -> None:
    key = load_or_create_token(file)
    assert len(key) == 64 and int(key, 16)
    assert load_or_create_token(file) == load_token_or_none(file) == key


def test_asking_for_it_makes_none(file: Path) -> None:
    assert load_token_or_none(file) is None
    assert not verify_token("0" * 64, path=file), "nor is there one that anybody could guess"
    assert not file.exists()


@pytest.mark.parametrize("cut", ["", "short", "k" * 31])
def test_one_that_was_cut_short_is_none(file: Path, cut: str) -> None:
    file.parent.mkdir()
    file.write_text(cut, encoding="utf-8")
    assert load_token_or_none(file) is None and not verify_token(cut, path=file)
    assert len(load_or_create_token(file)) == 64


def test_only_all_of_it_will_do(file: Path) -> None:
    key = load_or_create_token(file)
    assert verify_token(key, path=file) and verify_token(f" {key}\n", path=file)
    for wrong in (None, "", key[:-1], key.upper(), key + key, "0" * 64, "ü" * 64):
        assert not verify_token(wrong, path=file), wrong


def test_the_key_of_a_version_up_to_0_6_is_not_taken_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its extensions showed that one to whoever listened in the place of Cortex."""

    monkeypatch.setenv("HOME", str(tmp_path))
    older = auth_token_path().with_name("auth.token")
    older.parent.mkdir(parents=True, exist_ok=True)
    older.write_text(EXTERNAL, encoding="utf-8")
    assert load_token_or_none() is None
    assert load_or_create_token() != EXTERNAL
    assert not verify_token(EXTERNAL) and auth_token_path().is_relative_to(tmp_path)


# -- another one ------------------------------------------------------------


def test_when_there_is_another_one_the_old_one_opens_nothing(file: Path) -> None:
    old = load_or_create_token(file)
    new = rotate_token(file)
    assert new != old and verify_token(new, path=file)
    assert not verify_token(old, path=file), "at once, and not when some time has gone by"


def test_what_a_crash_has_left_is_in_nobodys_way(file: Path) -> None:
    load_or_create_token(file)
    file.with_name("key.tmp").write_text("half of a key", encoding="utf-8")
    assert verify_token(rotate_token(file), path=file)


def test_it_is_read_again_only_if_the_file_is_another_one(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every request asks for it, and waits for as long as that takes."""

    key, reads, read_text = load_or_create_token(file), 0, Path.read_text

    def counted(self: Path, *args: str, **more: str) -> str:
        nonlocal reads
        reads += self == file
        return read_text(self, *args, **more)

    monkeypatch.setattr(Path, "read_text", counted)
    assert all(verify_token(key, path=file) for _ in range(200)) and reads == 1
    another = rotate_token(file)
    assert verify_token(another, path=file) and not verify_token(key, path=file) and reads == 2
    # So it is if another process has made it.
    theirs = file.with_name("theirs")
    theirs.write_text(EXTERNAL, encoding="utf-8")
    theirs.replace(file)
    assert verify_token(EXTERNAL, path=file) and not verify_token(another, path=file) and reads == 3
    file.unlink()
    assert load_token_or_none(file) is None and not verify_token(EXTERNAL, path=file)
    assert verify_token(load_or_create_token(file), path=file)


def test_the_log_says_neither_the_key_nor_in_whose_home_it_is(
    file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The name of an account is often that of the person."""

    caplog.set_level(logging.DEBUG)
    keys = [load_or_create_token(file), rotate_token(file)]
    file.write_text("half", encoding="utf-8")
    keys.append(load_or_create_token(file))
    assert len(caplog.records) == 4
    for word in (*keys, "half", file.parent.name):
        assert word not in caplog.text


def test_two_homes_have_two_keys(tmp_path: Path) -> None:
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    key, other = load_or_create_token(ours), load_or_create_token(theirs)
    assert verify_token(key, path=ours) and verify_token(other, path=theirs)
    assert not verify_token(key, path=theirs) and not verify_token(other, path=ours)


# -- who can read it --------------------------------------------------------


@pytest.fixture
def everybody_may_read() -> Iterator[None]:
    """What is made without a word about rights can be read by every account of this Mac."""

    before = os.umask(0)
    yield
    os.umask(before)


@pytest.mark.skipif(sys.platform == "win32", reason="there are no such rights")
@pytest.mark.usefixtures("everybody_may_read")
def test_nobody_else_can_read_it_at_any_moment(file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Not even while it is written: it is made with these rights and does not get them later."""

    made: list[tuple[Path, int, int]] = []
    really = os.open

    def watched(path: str | Path, flags: int, mode: int = 0o777, **more: int) -> int:
        opened = really(path, flags, mode, **more)
        if Path(path).is_relative_to(file.parent):
            made.append((Path(path), flags, stat.S_IMODE(os.fstat(opened).st_mode)))
        return opened

    monkeypatch.setattr(os, "open", watched)
    key = [load_or_create_token(file), rotate_token(file)][-1]
    assert [rights for _, _, rights in made] == [0o600, 0o600]
    assert all(flags & os.O_EXCL for _, flags, _ in made), "nor is it written into a file of theirs"
    assert len({path for path, _, _ in made} | {file}) == 3, "each has a name of its own"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert (file.read_text("utf-8").strip(), [one.name for one in file.parent.iterdir()]) == (key, ["key"])
