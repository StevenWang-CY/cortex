"""The camera is released, whatever happens and whoever says that it is enough."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

import numpy as np
import pytest

from cortex.services.camera.frames import Frame
from cortex.services.camera.session import Lost, Patience, Session
from cortex.tests.unit.camera.double import IDENTIFIER, FakeDevice, Ledger, Scene, somebody

QUICK = Patience(first=0.15, next=0.08, look=0.02)


class Watched:
    """A session over a camera that follows a scene, and all that it said."""

    def __init__(
        self, scene: Scene, *, longest: float = 30.0, sink: Callable[[Frame], None] | None = None
    ) -> None:
        self.ledger = Ledger()
        self.device = FakeDevice(scene, somebody(), self.ledger)
        self.frames: list[float] = []
        self.ends: list[Lost | None] = []
        self.session = Session(
            self.device,
            sink or (lambda frame: self.frames.append(frame.at)),
            longest=longest,
            clock=time.monotonic,
            ended=lambda: self.ends.append(self.session.lost),
            patience=QUICK,
        )

    def wait(self) -> Lost | None:
        self.session.released.result(3.0)
        return self.session.lost


def slow_life(**more: object) -> Scene:
    return Scene(speed=1.0, **more)  # type: ignore[arg-type]


def test_frames_come_until_it_is_closed_and_then_the_light_is_off() -> None:
    use = Watched(slow_life())
    use.session.open()
    time.sleep(0.15)
    assert use.device.light and use.frames
    assert use.session.close(1.0)
    assert not use.device.light
    assert use.ledger.opened == use.ledger.released == 1
    assert use.session.lost == "closed"
    assert use.ends == ["closed"]


def test_it_can_be_closed_as_often_as_anybody_likes_and_from_everywhere() -> None:
    use = Watched(slow_life())
    use.session.open()
    time.sleep(0.05)
    threads = [threading.Thread(target=use.session.close, args=(1.0,)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(2.0)
    assert use.session.close(1.0) and use.session.close()
    assert use.ledger.released == 1


def test_closed_while_it_is_still_opening_it_is_released_as_soon_as_it_is_open() -> None:
    use = Watched(slow_life(begins_after=0.3))
    use.session.open()
    time.sleep(0.05)
    assert use.device.light
    began = time.monotonic()
    assert not use.session.close(0.05)
    assert time.monotonic() - began < 0.2  # nobody has to wait for macOS
    assert use.wait() == "closed"
    assert not use.device.light and use.ledger.released == 1
    assert use.frames == []


def test_closed_before_it_was_opened_the_light_never_comes_on() -> None:
    use = Watched(slow_life())
    assert not use.session.close()
    use.session.open()
    use.wait()
    assert use.ledger.opened == 0


def test_whoever_gets_the_frames_can_close_it_from_there() -> None:
    came_back: list[bool] = []

    def enough(_: Frame) -> None:
        came_back.append(use.session.close(5.0))

    use = Watched(slow_life(), sink=enough)
    use.session.open()
    use.wait()
    assert came_back == [False]  # it did not wait for its own end, and there was no second
    assert not use.device.light


def test_no_frame_is_handed_over_after_the_release() -> None:
    use = Watched(slow_life(late=50))
    use.session.open()
    time.sleep(0.05)
    use.session.close(1.0)
    n = len(use.frames)
    time.sleep(0.05)
    assert len(use.frames) == n


@pytest.mark.parametrize("what", ["lid", "taken", "gone", "stopped"])
def test_it_says_what_has_become_of_the_camera_and_releases_it(what: Lost) -> None:
    use = Watched(slow_life(frames=3, then=what))
    use.session.open()
    assert use.wait() == what
    assert use.ends == [what]
    assert not use.device.light and use.ledger.released == 1


def test_a_camera_that_sends_nothing_or_nothing_more_is_given_up() -> None:
    never = Watched(slow_life(frames=0))
    never.session.open()
    assert never.wait() == "silent"
    then_not = Watched(slow_life(frames=5))
    then_not.session.open()
    assert then_not.wait() == "silent"
    assert len(then_not.frames) == 5


def test_a_refusal_of_macos_comes_before_the_light() -> None:
    use = Watched(Scene(refuses="refused"))
    use.session.open()
    assert use.wait() == "refused"
    assert use.ledger.opened == 0


def test_another_program_that_sets_the_camera_to_another_picture_has_taken_it() -> None:
    show = somebody()
    ledger = Ledger()
    device = FakeDevice(
        slow_life(),
        lambda t, k: show(t, k) if k < 4 else tuple(p[:-120] for p in show(t, k)),  # type: ignore[return-value]
        ledger,
    )
    sizes: list[tuple[int, ...]] = []
    session = Session(
        device, lambda f: sizes.append(f.luma.shape),
        longest=9, clock=time.monotonic, patience=QUICK,
    )
    session.open()
    session.released.result(3.0)
    assert session.lost == "taken"
    assert set(sizes) == {(480, 640)}


def test_nobody_has_to_remember_to_close_it() -> None:
    use = Watched(slow_life(), longest=0.2)
    began = time.monotonic()
    use.session.open()
    assert use.wait() == "over"
    assert 0.18 < time.monotonic() - began < 1.0
    assert not use.device.light


def test_the_time_limit_goes_on_while_the_mac_sleeps() -> None:
    now = [100.0]
    ledger = Ledger()
    session = Session(
        FakeDevice(slow_life(), somebody(), ledger), lambda _: None,
        longest=60.0, patience=QUICK, clock=lambda: now[0],
    )
    session.open()
    time.sleep(0.05)
    now[0] += 8 * 3600
    session.released.result(3.0)
    assert session.lost == "over"


def test_what_macos_says_when_it_fails_goes_into_no_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    use = Watched(Scene(frames=0, then="error"))
    use.session.open()
    assert use.wait() == "broken"
    assert not use.device.light and use.ledger.released == 1
    assert "RuntimeError" in caplog.text
    assert IDENTIFIER not in caplog.text and "no format" not in caplog.text


def test_a_release_that_fails_or_an_end_nobody_can_take_does_not_hang() -> None:
    ledger = Ledger()

    class Stubborn(FakeDevice):
        def stop(self) -> None:
            super().stop()
            raise RuntimeError

    def nobody() -> None:
        raise ValueError

    session = Session(
        Stubborn(slow_life(), somebody(), ledger), lambda _: None,
        longest=9, clock=time.monotonic, ended=nobody, patience=QUICK,
    )
    session.open()
    time.sleep(0.05)
    assert session.close(1.0)


def test_it_remembers_how_long_ago_it_had_the_camera() -> None:
    now = [100.0]
    session = Session(
        FakeDevice(slow_life(), somebody(), Ledger()), lambda _: None,
        longest=60.0, patience=QUICK, clock=lambda: now[0],
    )
    assert session.had_it(1.0)  # it still has it, or is about to
    session.open()
    session.close(1.0)
    assert session.had_it(3.0)
    now[0] += 5.0
    assert not session.had_it(3.0)


def test_a_sink_that_fails_does_not_stop_the_camera_from_being_closed() -> None:
    def fail(_: Frame) -> None:
        raise RuntimeError

    show = somebody()

    class Tough(FakeDevice):
        """As in macOS, an error in the callback does not reach the camera."""

        def _run(self) -> None:
            deliver = self._deliver
            assert deliver is not None

            def safe(frame: Frame) -> None:
                try:
                    deliver(frame)
                except RuntimeError:
                    pass

            self._deliver = safe
            super()._run()

    ledger = Ledger()
    session = Session(
        Tough(slow_life(), show, ledger), fail,
        longest=9, clock=time.monotonic, patience=QUICK,
    )
    session.open()
    time.sleep(0.05)
    assert session.close(1.0)
    assert ledger.released == 1


def test_frames_are_shown_and_not_kept() -> None:
    """The arrays belong to macOS. Whoever wants something of them copies it."""

    seen: list[np.ndarray] = []
    use = Watched(slow_life(frames=2), sink=lambda frame: seen.append(frame.luma))
    use.session.open()
    use.wait()
    assert seen[0] is somebody()(0.0, 0)[0]
