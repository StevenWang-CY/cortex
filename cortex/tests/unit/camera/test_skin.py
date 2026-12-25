"""Where the skin is, what colour it has, and that following a face adds no rhythm."""

from __future__ import annotations

import numpy as np
import pytest

from cortex.services.camera import skin
from cortex.services.camera.waves import power
from cortex.tests.unit.camera.signals import face, noise


def test_there_are_58_patches_and_none_on_the_eyes_or_the_mouth() -> None:
    assert skin.PATCHES == skin.SKIN.sum() == 58
    for x, y in skin.ANCHORS[[0, 1, 3, 4]]:
        assert not skin.SKIN[int(y) // skin.CELL, int(x) // skin.CELL]
    assert skin.SKIN[140 // skin.CELL, 50 // skin.CELL]  # a cheek


def test_twelve_more_lie_beside_the_head_on_both_sides() -> None:
    assert len(skin.SAMPLES) == (58 + 12) * 36
    x = skin.SAMPLES[58 * 36 :, 0]
    assert ((x < -20) | (x > skin.WIDTH + 20)).all()
    assert (x < 0).sum() == (x > 0).sum()


@pytest.mark.parametrize("turn", [-20.0, 0.0, 15.0])
@pytest.mark.parametrize("size", [0.5, 1.0, 1.7])
def test_a_face_is_brought_upright_whatever_its_place_size_and_turn(turn: float, size: float) -> None:
    angle = np.radians(turn)
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    points = np.zeros((1, 76, 2))
    points[0, 0:6], points[0, 7:13] = skin.ANCHORS[0], skin.ANCHORS[1]
    points[0, 49], points[0, 26], points[0, 34] = skin.ANCHORS[2:]
    seen = points @ rotation.T * size + [150.0, 90.0]
    back = skin.to_face(seen)[0]
    again = seen[0] @ back[:, :2].T + back[:, 2]
    assert again[[49, 26, 34]] == pytest.approx(skin.ANCHORS[2:], abs=1e-6)
    assert again[0:6].mean(0) == pytest.approx(skin.ANCHORS[0], abs=1e-6)


def test_the_colours_are_those_of_the_picture() -> None:
    """Also from a cut-out, and without converting a single pixel."""

    red, green, blue = 170.0, 120.0, 100.0
    luma = np.full((480, 640), round(16 + 0.257 * red + 0.504 * green + 0.098 * blue), np.uint8)
    chroma = np.empty((240, 640), np.uint8)
    chroma[:, ::2] = round(128 - 0.148 * red - 0.291 * green + 0.439 * blue)
    chroma[:, 1::2] = round(128 + 0.439 * red - 0.368 * green - 0.071 * blue)
    place = skin.to_face(face(np.zeros(2), tremble=0.0))
    whole = skin.colours([(luma, chroma)], place[:1], [(0, 0)])
    assert whole[0] == pytest.approx(np.tile([red, green, blue], (58 + 12, 1)), abs=3.0)
    luma[:, :300] = 200  # a different left half, so that the place matters
    part = luma[40:392, 120:472].copy(), chroma[20:196, 120:472].copy()
    both = skin.colours([(luma, chroma), part], place, [(0, 0), (120, 40)])
    assert np.array_equal(both[0], both[1])
    assert not np.array_equal(both[0], whole[0])


def test_the_trembling_of_the_points_does_not_reach_the_colours() -> None:
    times, seen = np.arange(0, 30, 1 / 30), np.arange(0, 30, 2 / 15)
    points = face(seen, tremble=1.0, seed=1)
    calm = skin.steady(times, seen, points)
    raw = skin.to_face(points)
    f, before = power(raw[:, :, 2], 7.5, 1024)
    g, after = power(calm[::4, :, 2], 7.5, 1024)
    heart = (f > 0.7) & (f < 3.5)
    assert after[heart].sum() < 0.05 * before[heart].sum()


def test_a_face_that_really_moves_is_followed() -> None:
    times, seen = np.arange(0, 20, 1 / 30), np.arange(0, 20, 2 / 15)
    jump = np.where(seen > 10, 60.0, 0.0)
    places = skin.steady(times, seen, face(seen, nod=jump, tremble=0.2))
    down = places[:, 1, 2] - places[0, 1, 2]
    size = places[0, 1, 1]
    assert abs(down[times < 9.4]).max() < 2
    assert down[times > 10.5] / size == pytest.approx(-60.0, abs=2.0)


def test_every_frame_looks_equally_far_ahead_and_back() -> None:
    """If a frame could see more of the future than its neighbour, only because it was early
    in its batch, the batches would beat in the colours, sixty times a minute."""

    seen = np.arange(0, 12, 2 / 15)
    points = face(seen, nod=5 * noise((len(seen),), seed=3), seed=3)
    times = np.arange(3, 8, 1 / 30)
    whole = skin.steady(times, seen, points)
    for begin in range(0, len(times), 30):
        batch = times[begin : begin + 30]
        known = seen <= batch[-1] + skin.AHEAD + 1e-9
        old = seen >= batch[0] - skin.BEHIND - 1e-9
        some = skin.steady(batch, seen[known & old], points[known & old])
        assert some == pytest.approx(whole[begin : begin + 30], abs=1e-9)
