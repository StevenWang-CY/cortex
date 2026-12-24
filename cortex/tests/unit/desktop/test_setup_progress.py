"""Which stops somebody has been through, over a restart and over an update."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cortex.apps.desktop_shell.views.setup.progress import (
    STOPS,
    Progress,
    finished_path,
    progress_path,
)
from cortex.libs.config.settings import get_config
from cortex.libs.utils import platform

IN_0_4 = {"completed_steps": ["camera", "llm_backend"], "version": 1}
IN_0_6 = {
    "completed_steps": [
        "accessibility", "calibration", "camera", "extensions", "llm_backend", "macos_notifications",
    ],
    "version": 1,
}
"""As those versions have written them. The camera and macOS were steps of their own then."""


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    """What was passed, and whether it is over."""

    kept, over = tmp_path / "config" / "onboarding_state.json", tmp_path / "storage" / ".onboarding_complete"
    kept.parent.mkdir()
    over.parent.mkdir()
    return kept, over


def visited(progress: Progress) -> list[str]:
    """Where somebody is taken who goes on from stop to stop."""

    found, at = [], progress.next_after()
    while at is not None:
        found.append(STOPS[at][1])
        at = progress.next_after(at)
    return found


def test_it_is_kept_where_the_versions_before_have_kept_it() -> None:
    assert progress_path() == platform.get_config_dir() / "onboarding_state.json"
    assert finished_path() == Path(get_config().storage.path) / ".onboarding_complete"
    made = Progress()
    assert (made._path, made._finished) == (progress_path(), finished_path())


def test_somebody_new_is_taken_through_all_of_it(files: tuple[Path, Path]) -> None:
    progress = Progress(*files)
    assert visited(progress) == [name for _, name in STOPS]
    assert not progress.is_over and not progress.from_before


def test_somebody_goes_on_where_they_were(files: tuple[Path, Path]) -> None:
    Progress(*files).leave(0)
    Progress(*files).leave(1)
    assert Progress(*files).next_after() == 2
    assert Progress(*files).next_after(3) == 4
    for place in range(len(STOPS)):
        Progress(*files).leave(place)
    assert Progress(*files).next_after() is None and not Progress(*files).is_over
    Progress(*files).finish()
    assert Progress(*files).is_over and not Progress(*files).from_before


@pytest.mark.parametrize("kept", [IN_0_4, IN_0_6, None])
def test_whoever_knows_an_older_cortex_is_told_once_what_is_new(
    files: tuple[Path, Path], kept: dict[str, object] | None
) -> None:
    """Also if all that is left of it is the file that says it is over."""

    if kept is not None:
        files[0].write_text(json.dumps(kept))
    files[1].write_text("completed\n")
    progress = Progress(*files)
    assert progress.from_before and not progress.is_over
    assert visited(progress) == ["Focus and strain", "Another Mac"]
    assert [STOPS[place][1] for place in progress.done] == ["What it does", "Browser and editor", "Claude"]
    progress.finish()
    again = Progress(*files)
    assert again.is_over and not again.from_before


def test_the_permission_of_before_does_not_stand_for_the_estimate(files: tuple[Path, Path]) -> None:
    """Whoever let Cortex count keys then has not heard what is made of that now."""

    files[0].write_text(json.dumps(IN_0_6))
    assert "Focus and strain" in visited(Progress(*files))


def test_what_was_asked_before_and_is_not_asked_now_stays_as_it_was(files: tuple[Path, Path]) -> None:
    files[0].write_text(json.dumps(IN_0_4))
    progress = Progress(*files)
    assert visited(progress) == ["What it does", "Focus and strain", "Browser and editor", "Another Mac"], (
        "they had not been to the end, so what they have not answered is asked"
    )
    progress.leave(0)
    assert json.loads(files[0].read_text()) == {
        "completed_steps": ["camera", "llm_backend", "what_it_does"], "version": 1,
    }


@pytest.mark.parametrize(("text", "over", "before"), [
    ("completed 2\n", True, False), ("completed 3\n", True, False), ("completed\n", False, True),
    ("", False, True), ("yes", False, True),
])
def test_the_file_at_the_end_says_of_which_generation(
    files: tuple[Path, Path], text: str, over: bool, before: bool
) -> None:
    files[1].write_text(text)
    progress = Progress(*files)
    assert (progress.is_over, progress.from_before) == (over, before)


@pytest.mark.parametrize("text", ["", "{", "[]", '{"completed_steps": 3}', '{"version": 2}', "null"])
def test_a_file_that_cannot_be_read_begins_at_the_beginning(files: tuple[Path, Path], text: str) -> None:
    files[0].write_text(text)
    progress = Progress(*files)
    assert progress.done == () and progress.next_after() == 0
    progress.leave(0)
    assert Progress(*files).done == (0,)


def test_nobody_is_held_up_by_a_disk_that_takes_nothing(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    progress = Progress(tmp_path / "file" / "state.json", tmp_path / "file" / "over")
    progress.leave(0)
    progress.finish()
    assert progress.next_after() == 1 and not progress.is_over
