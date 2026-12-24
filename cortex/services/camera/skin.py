"""Where skin is in a face, and what colour it has in a frame.

Every face is brought to one upright picture, 192 wide and 256 high, by shifting, turning
and sizing it. That picture is cut into cells of 16 x 16. In 58 of them there is skin in
everybody: not the eyes, the mouth, the hair or the edge. Twelve more lie beside the head,
where no heart beats. What beats there as well comes from the camera, a lamp or the wall.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from cortex.services.camera.waves import Array

Plane = NDArray[np.uint8]

WIDTH, HEIGHT, CELL = 192, 256, 16
ANCHORS: Array = np.array(
    [[60.0, 90.0], [132.0, 90.0], [96.0, 131.5], [66.5, 170.0], [125.5, 170.0]]
)
"""Where the two eyes, the tip of the nose and the corners of the mouth lie in it: the usual
face of 36 people, made alike on both sides."""

LEFT_EYE, RIGHT_EYE, NOSE_TIP, MOUTH = slice(0, 6), slice(7, 13), 49, (26, 34)
"""Which of Vision's 76 points these are."""
STEADY = [46, 47, 48, 49, 0, 7]
"""The ridge of the nose and a corner of each eye. They move with the head and nothing else."""

QUICK, CALM, GIVE = 0.12, 0.6, 1.5
AHEAD, BEHIND = 0.5, 1.8
"""Seconds. A frame is read with the points from so long before it to so long after it. With
less ahead the pulse becomes weaker, and with more it becomes no stronger."""


def _cells() -> NDArray[np.bool_]:
    y, x = np.mgrid[0 : HEIGHT // CELL, 0 : WIDTH // CELL] * CELL + CELL / 2
    face = ((x - 96) / 70) ** 2 + ((y - 122) / 100) ** 2 <= 1
    eyes = (np.abs(y - 88) < 24) & (np.abs(x - 96) > 14) & (np.abs(x - 96) < 66)
    mouth = (np.abs(y - 172) < 14) & (np.abs(x - 96) < 34)
    return np.asarray(face & ~eyes & ~mouth)


def _samples(along: int) -> Array:
    """The points at which the cells are read, ``along`` x ``along`` in each."""

    row, column = np.nonzero(SKIN)
    corners = np.concatenate([np.stack([column, row], 1) * float(CELL), BESIDE])
    step = (np.arange(along) + 0.5) / along * CELL
    inside = np.stack(np.meshgrid(step, step), -1).reshape(-1, 2)
    return np.asarray((corners[:, None] + inside[None]).reshape(-1, 2))


SKIN = _cells()
PATCHES = int(SKIN.sum())
BESIDE: Array = np.array(
    [[x, y] for y in (32.0, 64.0, 96.0) for x in (-60.0, -36.0, 212.0, 236.0)]
)
"""The upper left corners of those beside the head."""
SAMPLES = _samples(6)


def head(points: Array) -> Array:
    """Where the head is, from the left and from the top, and how wide the face, in pixels.
    More than these three numbers is not kept of a face."""

    return np.array([*points[STEADY].mean(0), np.ptp(points[:, 0])])


def to_face(points: Array) -> Array:
    """What brings each frame to the face picture, as (n, 2, 3), for (n, 76, 2) points."""

    p = np.asarray(points, float)
    eyes = p[:, LEFT_EYE].mean(1), p[:, RIGHT_EYE].mean(1)
    a = np.stack([*eyes, p[:, NOSE_TIP], p[:, MOUTH[0]], p[:, MOUTH[1]]], 1)
    centre, goal = a.mean(1), ANCHORS.mean(0)
    s, d = a - centre[:, None], ANCHORS - goal
    size = (s**2).sum((1, 2))
    along = (s * d).sum((1, 2)) / size
    across = (s[..., 0] * d[:, 1] - s[..., 1] * d[:, 0]).sum(1) / size
    m = np.zeros((len(p), 2, 3))
    m[:, 0, 0], m[:, 0, 1], m[:, 1, 0], m[:, 1, 1] = along, -across, across, along
    m[:, :, 2] = goal - np.einsum("nij,nj->ni", m[:, :, :2], centre)
    return m


def steady(times: Array, seen: Array, points: Array) -> Array:
    """The same for every frame, from points that were seen a few times a second.

    Points tremble, and trembling at the pace of a heart would be read as a pulse. So the
    mean over ``CALM`` seconds counts, except while the face really moves: the further the
    ``QUICK`` mean is from the calm one, in pixels of the face picture against ``GIVE``, the
    more the quick one counts.

    Every frame looks equally far ahead and back. If those that happen to be last in a batch
    looked less far ahead, the batches would leave a rhythm of their own in the colours.
    """

    each = to_face(points)
    apart = times[:, None] - seen[None]
    counts = (apart >= -AHEAD - 1e-6) & (apart <= BEHIND + 1e-6)

    def mean(width: float) -> Array:
        weight = np.exp(-0.5 * (apart / width) ** 2) * counts + 1e-300
        weight /= weight.sum(1, keepdims=True)
        return np.asarray(np.einsum("ts,sab->tab", weight, each))

    calm, quick = mean(CALM), mean(QUICK)
    back = np.linalg.inv(calm[:, :, :2])
    there = np.einsum("nij,nkj->nki", back, ANCHORS[None] - calm[:, None, :, 2])
    off = np.einsum("nij,nkj->nki", quick[:, :, :2], there) + quick[:, None, :, 2] - ANCHORS
    moved = (off**2).sum(-1).mean(1)
    share = (moved / (moved + GIVE**2))[:, None, None]
    return np.asarray(calm * (1 - share) + quick * share)


def colours(
    planes: Sequence[tuple[Plane, Plane]], places: Array, corners: Sequence[tuple[int, int]]
) -> Array:
    """Mean red, green and blue of all cells in each of some frames, as (n, 70, 3): first the
    58 on the skin, then the twelve beside the head.

    They come from the camera's own ``planes``: a brightness for each pixel, and one Cb and
    one Cr for every four. A mean of colours is the colour of the means, so no pixel has to
    be converted. ``corners`` says where in its frame each of them was cut out.
    """

    back = np.linalg.inv(places[:, :, :2]).transpose(0, 2, 1)
    at = (SAMPLES[None] - places[:, None, :, 2]) @ back - np.array(corners, float)[:, None]
    found = np.empty((3, *at.shape[:2]), np.uint8)
    for i, (luma, chroma) in enumerate(planes):
        high, wide = luma.shape
        x = np.clip(at[i, :, 0], 0, wide - 1).astype(np.int32)
        y = np.clip(at[i, :, 1], 0, high - 1).astype(np.int32)
        pair = (y >> 1) * wide + (x & ~1)
        luma.ravel().take(y * wide + x, out=found[0, i], mode="clip")
        colour = chroma.ravel()
        colour.take(pair, out=found[1, i], mode="clip")
        colour.take(pair + 1, out=found[2, i], mode="clip")
    in_each = len(SAMPLES) // (PATCHES + len(BESIDE))
    sums = found.reshape(3, len(planes), -1, in_each).sum(3, dtype=np.uint32)
    light, cb, cr = sums / in_each - np.array([16.0, 128.0, 128.0])[:, None, None]
    light = 1.164 * light
    red, blue = light + 1.596 * cr, light + 2.017 * cb
    return np.stack([red, light - 0.392 * cb - 0.813 * cr, blue], 2)
