"""The camera is released, whatever happens and whoever says that it is enough."""

from __future__ import annotations

import logging
import threading
import time
import weakref
from collections.abc import Callable

import numpy as np
import pytest

from cortex.services.camera.frames import Frame
from cortex.services.camera.session import Lost, Patience, Session
from cortex.tests.unit.camera.double import IDENTIFIER, FakeDevice, Ledger, Scene, somebody

PATIENT = Patience(first=3.0, next=3.0, look=0.02)
"""Pictures come late if the Mac has much to do. That must not look as if none came any more."""
QUICK = Patience(first=0.4, next=0.4, look=0.02)
"""For whoever waits until none comes."""


def takes_all(_: Frame) -> bool:
    return True


class Watched:
    """A session over a camera that follows a scene, and all that it said."""

    def __init__(
        self,
        scene: Scene,
        *,
        longest: float = 30.0,
        sink: Callable[[Frame], object] | None = None,
        patience: Patience = PATIENT,
    ) -> None:
        self.ledger = Ledger()
        self.device = FakeDevice(scene, somebody(), self.ledger)
        self.frames: list[float] = []
        self.ends: list[Lost | None] = []
        note = sink or (lambda frame: self.frames.append(frame.at))
        self.session = Session(
            self.device,
            lambda frame: note(frame) is not False,
            longest=longest,
            clock=time.monotonic,
            ended=lambda: self.ends.append(self.session.lost),
            patience=patience,
        )

    def wait(self) -> Lost | None:
        self.session.released.result(6.0)
        return self.session.lost

    def until_one_comes(self) -> None:
        end = time.monotonic() + 3.0
        while not self.frames and time.monotonic() < end:
            time.sleep(0.005)


def slow_life(**more: object) -> Scene:
    return Scene(speed=1.0, **more)  # type: ignore[arg-type]


def test_frames_come_until_it_is_closed_and_then_the_light_is_off() -> None:
    use = Watched(slow_life())
    use.session.open()
    use.until_one_comes()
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
    use = Watched(slow_life(begins_after=1.5))
    use.session.open()
    end = time.monotonic() + 1.0
    while not use.device.light and time.monotonic() < end:
        time.sleep(0.005)
    assert use.device.light
    assert not use.session.close(0.05)
    assert use.device.light  # nobody has to wait for macOS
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


def test_when_nobody_wants_another_frame_the_light_goes_out_at_once() -> None:
    use = Watched(slow_life(), sink=lambda frame: False)
    began = time.monotonic()
    use.session.open()
    assert use.wait() == "unread"
    assert time.monotonic() - began < 1.0
    assert not use.device.light and use.ledger.released == 1


def test_who_closes_it_while_it_does_not_open_has_closed_it() -> None:
    """What macOS says of a camera that is taken away from it again is no news for anybody."""

    use = Watched(Scene(begins_after=0.2, frames=0, then="error"))
    use.session.open()
    time.sleep(0.05)
    use.session.close()
    assert use.wait() == "closed"


def test_nobody_who_waits_for_the_release_can_call_it_off() -> None:
    use = Watched(slow_life(ends_after=0.1))
    use.session.open()
    time.sleep(0.05)
    use.session.close()
    assert not use.session.released.cancel()
    assert use.wait() == "closed" and use.session.close()


def test_without_a_thread_nothing_is_opened_and_all_is_released(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    use = Watched(slow_life())
    monkeypatch.setattr(threading.Thread, "start", refuse)
    with pytest.raises(RuntimeError):
        use.session.open()
    assert use.session.close() and use.session.lost == "broken"
    assert use.ledger.opened == 0 and use.ends == ["broken"]


def test_when_all_is_over_it_holds_on_to_nobody() -> None:
    """A session is remembered until the next one. What it brought its frames to is not."""

    class Work:
        def take(self, frame: Frame) -> bool:
            return True

        def over(self) -> None: ...

    work = Work()
    gone = weakref.ref(work)
    session = Session(
        FakeDevice(slow_life(), somebody(), Ledger()), work.take,
        longest=9, clock=time.monotonic, ended=work.over, patience=PATIENT,
    )
    session.open()
    time.sleep(0.05)
    session.close(1.0)
    del work
    time.sleep(0.05)
    assert gone() is None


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
    never = Watched(slow_life(frames=0), patience=QUICK)
    never.session.open()
    assert never.wait() == "silent"
    then_not = Watched(slow_life(frames=5), patience=QUICK)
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

    def note(frame: Frame) -> bool:
        sizes.append(frame.luma.shape)
        return True

    session = Session(
        device, note,
        longest=9, clock=time.monotonic, patience=PATIENT,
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
        FakeDevice(slow_life(), somebody(), ledger), takes_all,
        longest=60.0, patience=PATIENT, clock=lambda: now[0],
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
        Stubborn(slow_life(), somebody(), ledger), takes_all,
        longest=9, clock=time.monotonic, ended=nobody, patience=PATIENT,
    )
    session.open()
    time.sleep(0.05)
    assert session.close(1.0)


def test_it_remembers_how_long_ago_it_had_the_camera() -> None:
    now = [100.0]
    session = Session(
        FakeDevice(slow_life(), somebody(), Ledger()), takes_all,
        longest=60.0, patience=PATIENT, clock=lambda: now[0],
    )
    assert session.had_it(1.0)  # it still has it, or is about to
    session.open()
    time.sleep(0.05)
    session.close(1.0)
    assert session.had_it(3.0)
    now[0] += 5.0
    assert not session.had_it(3.0)


@pytest.mark.parametrize("scene", [Scene(refuses="lid"), slow_life(frames=3, then="taken")])
def test_a_camera_that_it_never_had_or_that_was_taken_from_it_was_not_its_own(scene: Scene) -> None:
    """Then a camera that is in use is in use by somebody else."""

    use = Watched(scene)
    use.session.open()
    use.wait()
    assert not use.session.had_it(3.0)


def test_a_sink_that_fails_does_not_stop_the_camera_from_being_closed() -> None:
    def fail(_: Frame) -> bool:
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
        longest=9, clock=time.monotonic, patience=PATIENT,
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
