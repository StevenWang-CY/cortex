"""Every part and every window, in every state, by day and by night."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import Kind, theme
from cortex.scripts import desktop_gallery
from cortex.scripts.desktop_scenes import Scene, documents
from cortex.tests.support.desktop import (
    assert_all_named,
    assert_at_rest,
    assert_in_the_colours_of_the_design,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    assert_quiet,
    assert_readable,
    assert_the_ring_crosses_no_words,
    pump,
)

SCENES = list(desktop_gallery.scenes())


def built(scene: Scene, kind: Kind) -> QWidget:
    theme().show(kind)
    window = scene.show()
    window.activateWindow()
    pump()
    return window


@pytest.mark.parametrize("kind", desktop_gallery.KINDS)
@pytest.mark.parametrize("scene", SCENES, ids=[scene.name for scene in SCENES])
def test_it_can_be_read_heard_and_reached(scene: Scene, kind: Kind) -> None:
    window = built(scene, kind)
    assert_readable(window)
    if kind == "day":  # By night everything stands in the same place.
        assert_nothing_clipped(window)
        assert_all_named(window)
        assert_order_follows_the_page(window)
        assert_the_ring_crosses_no_words(window)
    if scene.view:
        assert_quiet(window)
    if not scene.foreign:
        assert_in_the_colours_of_the_design(window)


@pytest.mark.parametrize("scene", SCENES, ids=[scene.name for scene in SCENES])
def test_nothing_moves_when_nothing_happens(scene: Scene) -> None:
    window = built(scene, "day")
    assert_at_rest(window)
    theme().show("night")
    assert_at_rest(window)


def test_the_pictures_are_written(tmp_path: Path) -> None:
    drawn = desktop_gallery.draw(tmp_path, only="notice")
    assert [name for name, _ in drawn] == ["notice"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["notice-day.png", "notice-night.png"]
    assert "notice-night.png" in desktop_gallery._index(drawn)


def test_the_gallery_leaves_only_pictures(tmp_path: Path) -> None:
    out, temporary = tmp_path / "out", tmp_path / "temporary"
    temporary.mkdir()
    ran = subprocess.run(
        [sys.executable, "-m", "cortex.scripts.desktop_gallery", str(out), "--only", "notice", "--scale", "1"],
        env={**os.environ, "TMPDIR": str(temporary)}, capture_output=True, text=True, timeout=60,
    )
    assert ran.returncode == 0, ran.stderr
    assert sorted(path.name for path in out.iterdir()) == ["index.html", "notice-day.png", "notice-night.png"]
    assert not list(temporary.iterdir())


def test_every_state_of_the_contract_has_a_scene() -> None:
    names = [scene.name for scene in SCENES]
    assert len(set(names)) == len(names), "two pictures would have one file"
    for kind, drawing in (
        ("day", "timetable"), ("day", "today"), ("days", "days"), ("focus", "focus"),
        ("spoken", "interruptions"), ("suggestion", "stops"),
    ):
        assert {f"{drawing}, {state}" for state in documents(kind)} <= set(names)
