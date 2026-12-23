"""Faces, as Vision finds them, and where to look for them the next time."""

from __future__ import annotations

import numpy as np
import pytest

from cortex.services.camera.boxes import Box, next_box
from cortex.tests.unit.camera.double import Person, Studio, template


def test_the_next_box_holds_the_whole_face_and_some_room() -> None:
    points = np.array([200.0, 100.0]) + template() * [120.0, 165.0]
    box = next_box(points)
    low, high = points.min(0), points.max(0)
    assert box.width == box.height
    assert box.x < low[0] and box.x + box.width > high[0]
    middle = (low + high) / 2
    assert box.middle == pytest.approx(tuple(middle))


def test_a_box_can_be_moved_into_a_cut_out_and_back() -> None:
    box = Box(100.0, 50.0, 80.0, 90.0)
    assert box.moved(-40, -16) == Box(60.0, 34.0, 80.0, 90.0)
    assert box.moved(-40, -16).moved(40, 16) == box


def test_on_a_picture_without_a_face_vision_finds_none_and_points_are_not_believed() -> None:
    """Vision itself: it answers with 76 points also for a wall."""

    pytest.importorskip("Vision")
    from cortex.services.camera.faces import Faces

    faces = Faces()
    faces.warm()
    luma, chroma = Studio(Person(here=lambda t: False)).picture(0.0)
    assert faces.find(luma, chroma) == []
    for x, y, side in ((40, 30, 160), (300, 200, 220), (420, 60, 120)):
        assert faces.points(luma, chroma, Box(x, y, side, side)) is None


def test_the_same_buffer_serves_pictures_of_the_same_size() -> None:
    pytest.importorskip("Vision")
    from cortex.services.camera.faces import Faces
    from cortex.services.camera.planes import plane_of

    faces = Faces()
    luma, chroma = Studio(Person()).picture(0.0)
    small = luma[40:392, 120:472], chroma[20:196, 120:472]
    first = faces._picture(luma, chroma)
    assert faces._picture(luma, chroma) is first
    cut = faces._picture(*small)
    assert cut is not first and len(faces._pictures) == 2
    import Quartz

    Quartz.CVPixelBufferLockBaseAddress(cut, 0)
    try:
        assert np.array_equal(plane_of(cut, 0)[:352, :352], small[0])
        assert np.array_equal(plane_of(cut, 1)[:176, :352], small[1])
    finally:
        Quartz.CVPixelBufferUnlockBaseAddress(cut, 0)
