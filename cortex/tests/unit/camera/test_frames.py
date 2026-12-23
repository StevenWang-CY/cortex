"""What is kept of a frame, and the room in which it waits."""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from cortex.services.camera.frames import (
    BLOCK,
    MOST,
    ROOM,
    SIDE,
    Behind,
    Frame,
    Ring,
    Window,
    coarse,
    cut,
)
from cortex.tests.unit.camera.double import HIGH, PACE, WIDE

RNG = np.random.default_rng(0)
LUMA = RNG.integers(0, 256, (HIGH, WIDE), np.uint8)
CHROMA = RNG.integers(0, 256, (HIGH // 2, WIDE), np.uint8)


def frame(at: float) -> Frame:
    return Frame(at, LUMA, CHROMA)


def test_of_a_frame_only_the_face_and_the_chest_are_kept() -> None:
    window = Window((40, 16), (80, 320, 30, 12))
    kept = cut(frame(1.0), window)
    assert np.array_equal(kept.luma, LUMA[16 : 16 + SIDE, 40 : 40 + SIDE])
    assert np.array_equal(kept.chroma, CHROMA[8 : 8 + SIDE // 2, 40 : 40 + SIDE])
    assert kept.chest is not None and kept.chest.shape == (12, 30)
    assert kept.corner == (40, 16)


def test_while_nobody_knows_where_the_face_is_the_whole_frame_is_kept() -> None:
    kept = cut(frame(1.0), None)
    assert np.array_equal(kept.luma, LUMA) and kept.corner == (0, 0)


def test_nothing_that_is_kept_lies_in_the_memory_of_the_camera() -> None:
    """macOS uses it for the next picture as soon as the call is over."""

    for window in (None, Window((0, 0), (0, 0, 4, 4))):
        kept = cut(frame(1.0), window)
        assert not np.shares_memory(kept.luma, LUMA)
        assert not np.shares_memory(kept.chroma, CHROMA)
        assert kept.chest is None or not np.shares_memory(kept.chest, LUMA)


def test_the_coarse_picture_is_the_mean_of_its_blocks() -> None:
    smooth = np.add.outer(np.arange(HIGH) // 4, np.arange(WIDE) // 8).astype(np.uint8)
    found = coarse(smooth, 16, 40, 10, 6)
    for row, column in ((0, 0), (5, 9), (3, 4)):
        block = smooth[40 + row * BLOCK :, 16 + column * BLOCK :][:BLOCK, :BLOCK]
        assert found[row, column] == pytest.approx(block.mean(), abs=1.0)


def test_whoever_waits_gets_a_whole_batch_or_what_there_is_when_they_lose_patience() -> None:
    ring = Ring()
    for k in range(16):
        ring.put(frame(k / PACE))
    assert len(ring.take(1.0, 5.0)) == 16
    ring.put(frame(2.0))
    began = time.monotonic()
    assert [kept.at for kept in ring.take(1.0, 0.05)] == [2.0]
    assert ring.take(1.0, 0.05) == []
    assert time.monotonic() - began < 0.5


def test_a_batch_that_becomes_full_wakes_whoever_waits() -> None:
    ring = Ring()

    def camera() -> None:
        for k in range(16):
            ring.put(frame(k / PACE))
            time.sleep(0.002)

    thread = threading.Thread(target=camera)
    thread.start()
    began = time.monotonic()
    assert len(ring.take(1.0, 5.0)) == 16
    assert time.monotonic() - began < 1.0
    thread.join()


def test_work_that_falls_behind_ends_and_the_room_is_empty() -> None:
    ring = Ring()
    for k in range(int((ROOM + 2) * PACE)):
        ring.put(frame(k / PACE))
    with pytest.raises(Behind):
        ring.take(1.0, 1.0)
    assert not ring._cuts


def test_the_room_is_limited_also_for_a_clock_that_stands_still() -> None:
    ring = Ring()
    for _ in range(2 * MOST):
        ring.put(frame(5.0))
    assert len(ring._cuts) <= MOST + 1
    with pytest.raises(Behind):
        ring.take(1.0, 1.0)


def test_of_a_glance_only_every_fourth_of_a_second_is_kept() -> None:
    ring = Ring()
    ring.every = 0.25
    for k in range(30):
        ring.put(frame(k / PACE))
    ats = [kept.at for kept in ring.take(0.0, 1.0)]
    assert len(ats) == 8 and min(np.diff(ats)) >= 0.25
    ring.put(frame(-100.0))  # a clock that is set does not stop it
    assert len(ring.take(0.0, 1.0)) == 1


def test_a_ring_that_is_closed_keeps_nothing_and_nobody_waiting() -> None:
    ring = Ring()
    ring.put(frame(0.0))
    waiting = threading.Thread(target=ring.take, args=(9.0, 30.0))
    waiting.start()
    time.sleep(0.02)
    ring.close()
    waiting.join(1.0)
    assert not waiting.is_alive()
    ring.put(frame(1.0))
    assert ring.take(0.0, 5.0) == []
