"""What Cortex does with AVFoundation, in front of a double that objects to every wrong step.

The double knows what the headers of macOS promise: a format can only be set while the camera
is locked, a session only be changed between two words, and nothing may be left behind.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

if sys.platform != "darwin":
    pytest.skip("AVFoundation is a part of macOS", allow_module_level=True)

import CoreMedia
import Quartz

from cortex.services.camera import cameras, capture
from cortex.services.camera.capture import PACE, Capture, Stamps, frame_of
from cortex.services.camera.frames import Frame
from cortex.services.camera.planes import F420V, plane_of
from cortex.services.camera.session import Lost, Trouble

GRANTED, REFUSED, NOT_ASKED = 3, 2, 0
PRESET = "640x480"


def lasts(pace: float) -> Any:
    """One picture at this pace, written in the odd way in which cameras write it."""

    return CoreMedia.CMTimeMake(1_000_000, round(pace * 1_000_000) + 1)


class Format:
    def __init__(self, wide: int, high: int, slowest: float = 1.0, fastest: float = 30.0) -> None:
        self.size = wide, high
        self._range = SimpleNamespace(
            minFrameRate=lambda: slowest, maxFrameRate=lambda: fastest,
            minFrameDuration=lambda: lasts(fastest), maxFrameDuration=lambda: lasts(slowest),
        )
        wrong, self._described = CoreMedia.CMVideoFormatDescriptionCreate(
            None, F420V, wide, high, None, None
        )
        assert not wrong

    def formatDescription(self) -> Any:  # noqa: N802 - the names are those of macOS
        return self._described

    def videoSupportedFrameRateRanges(self) -> list[Any]:  # noqa: N802
        return [self._range]


class Camera:
    """An ``AVCaptureDevice``."""

    def __init__(self, macos: Macos) -> None:
        self.macos = macos
        self.said: dict[str, bool] = {"isConnected": True}
        self.locked = False
        self.shapes = [Format(1920, 1080), Format(640, 480), Format(1280, 720)]
        self.active: Format | None = None
        self.lasting: list[float] = []

    def __getattr__(self, name: str) -> Callable[[], bool]:
        if name in {"isConnected", "isSuspended", "isInUseByAnotherApplication",
                    "isContinuityCamera"}:
            return lambda: self.said.get(name, False)
        raise AttributeError(name)

    def localizedName(self) -> str:  # noqa: N802
        return "MacBook Air Camera"

    def modelID(self) -> str:  # noqa: N802
        return "FaceTime HD Camera"

    def deviceType(self) -> str:  # noqa: N802
        return "AVCaptureDeviceTypeBuiltInWideAngleCamera"

    def formats(self) -> list[Format]:
        return self.shapes

    def lockForConfiguration_(self, _: None) -> tuple[bool, None]:  # noqa: N802
        self.locked = not self.macos.no_lock
        return self.locked, None

    def unlockForConfiguration(self) -> None:  # noqa: N802
        assert self.locked
        self.locked = False

    def setActiveFormat_(self, shape: Format) -> None:  # noqa: N802
        assert self.locked and not self.macos.sessions[0].running
        self.active = shape

    def setActiveVideoMinFrameDuration_(self, lasts: Any) -> None:  # noqa: N802
        assert self.locked and self.active is not None
        self.lasting.append(CoreMedia.CMTimeGetSeconds(lasts))

    setActiveVideoMaxFrameDuration_ = setActiveVideoMinFrameDuration_  # noqa: N815


class Output:
    """An ``AVCaptureVideoDataOutput``."""

    def __init__(self) -> None:
        self.settings: dict[Any, int] = {}
        self.drops_late_ones = False
        self.delegate: Any = None

    def setAlwaysDiscardsLateVideoFrames_(self, yes: bool) -> None:  # noqa: N802
        self.drops_late_ones = yes

    def setVideoSettings_(self, settings: dict[Any, int]) -> None:  # noqa: N802
        self.settings = settings

    def setSampleBufferDelegate_queue_(self, delegate: Any, queue: Any) -> None:  # noqa: N802
        assert (delegate is None) == (queue is None)
        self.delegate = delegate


class CaptureSession:
    """An ``AVCaptureSession``."""

    def __init__(self, macos: Macos) -> None:
        self.macos = macos
        self.changing = self.running = False
        self.stopped = 0
        self.preset = ""
        self.inside: list[Any] = []
        self.outputs: list[Output] = []

    def beginConfiguration(self) -> None:  # noqa: N802
        assert not self.changing
        self.changing = True

    def commitConfiguration(self) -> None:  # noqa: N802
        assert self.changing
        self.changing = False

    def canSetSessionPreset_(self, _: str) -> bool:  # noqa: N802
        return True

    def setSessionPreset_(self, preset: str) -> None:  # noqa: N802
        assert self.changing
        self.preset = preset

    def canAddInput_(self, _: Any) -> bool:  # noqa: N802
        return not self.macos.takes_no_input

    def addInput_(self, source: Any) -> None:  # noqa: N802
        assert self.changing
        self.inside.append(source)

    def canAddOutput_(self, _: Output) -> bool:  # noqa: N802
        return not self.macos.takes_no_output

    def addOutput_(self, output: Output) -> None:  # noqa: N802
        assert self.changing and output.delegate is not None
        self.outputs.append(output)

    def inputs(self) -> list[Any]:
        return self.inside

    def removeInput_(self, source: Any) -> None:  # noqa: N802
        self.inside.remove(source)

    def startRunning(self) -> None:  # noqa: N802
        camera = self.macos.camera
        assert not self.changing and self.inside and self.outputs
        assert camera.locked == (not self.macos.no_lock)  # or the preset would set the camera anew
        if self.macos.start_raises:
            raise RuntimeError("AVFoundation says something about FaceTime HD Camera")
        self.running = not self.macos.does_not_run
        camera.said |= self.macos.once_open

    def isRunning(self) -> bool:  # noqa: N802
        return self.running

    def stopRunning(self) -> None:  # noqa: N802
        self.running = False
        self.stopped += 1


class Macos:
    """AVFoundation, and what this Mac and its person make of it."""

    def __init__(self) -> None:
        self.camera = Camera(self)
        self.sessions: list[CaptureSession] = []
        self.permission = GRANTED
        self.answers: int | None = None
        """What the person answers when they are asked. ``None``: nothing."""
        self.asked = 0
        self.centre_stage, self.control = False, "user"
        self.no_lock = self.start_raises = self.does_not_run = False
        self.takes_no_input = self.takes_no_output = self.no_input = False
        self.once_open: dict[str, bool] = {}
        self.outputs: list[Output] = []

    def namespace(self) -> SimpleNamespace:
        def session() -> CaptureSession:
            self.sessions.append(CaptureSession(self))
            return self.sessions[-1]

        def output() -> Output:
            self.outputs.append(Output())
            return self.outputs[-1]

        def made(make: Callable[[], Any]) -> Any:
            return SimpleNamespace(alloc=lambda: SimpleNamespace(init=make))

        def ask(_: str, answered: Callable[[bool], None]) -> None:
            self.asked += 1
            if self.answers is not None:
                self.permission = self.answers
                threading.Timer(0.02, answered, (self.answers == GRANTED,)).start()

        def control(mode: str) -> None:
            self.control = mode

        def centre_stage(yes: bool) -> None:
            assert self.control == "app"  # macOS raises an exception otherwise
            self.centre_stage = yes

        return SimpleNamespace(
            AVCaptureDevice=SimpleNamespace(
                authorizationStatusForMediaType_=lambda _: self.permission,
                requestAccessForMediaType_completionHandler_=ask,
                isCenterStageEnabled=lambda: self.centre_stage,
                setCenterStageControlMode_=control,
                setCenterStageEnabled_=centre_stage,
            ),
            AVCaptureDeviceInput=SimpleNamespace(
                deviceInputWithDevice_error_=lambda device, _: (
                    (None, "error") if self.no_input else (SimpleNamespace(device=device), None)
                )
            ),
            AVCaptureSession=made(session),
            AVCaptureVideoDataOutput=made(output),
            AVMediaTypeVideo="vide",
            AVCaptureSessionPreset640x480=PRESET,
            AVAuthorizationStatusNotDetermined=NOT_ASKED,
            AVAuthorizationStatusAuthorized=GRANTED,
            AVCaptureCenterStageControlModeApp="app",
            AVCaptureCenterStageControlModeUser="user",
        )


@pytest.fixture
def macos(monkeypatch: pytest.MonkeyPatch) -> Macos:
    made = Macos()
    monkeypatch.setattr(capture, "AV", made.namespace())
    monkeypatch.setattr(cameras, "choose", lambda chosen: made.camera)
    return made


def opened(frames: list[Frame] | None = None) -> Capture:
    use = Capture(None, time.monotonic)
    use.prepare(threading.Event())
    use.start((lambda _: None) if frames is None else frames.append)
    return use


def nothing_is_left(macos: Macos) -> bool:
    return (
        all(not s.running and s.stopped and not s.inside for s in macos.sessions)
        and all(output.delegate is None for output in macos.outputs)
        and not macos.camera.locked
        and macos.control == "user"
    )


# -- opening -----------------------------------------------------------------


def test_it_opens_the_smallest_format_at_exactly_fifteen_pictures_a_second(macos: Macos) -> None:
    use = opened()
    session, output = macos.sessions[0], macos.outputs[0]
    assert session.running and session.preset == PRESET
    assert macos.camera.active is not None and macos.camera.active.size == (640, 480)
    assert macos.camera.lasting == pytest.approx([1 / 15, 1 / 15], rel=1e-5)
    assert output.drops_late_ones
    assert output.settings == {
        Quartz.kCVPixelBufferPixelFormatTypeKey: F420V,
        Quartz.kCVPixelBufferWidthKey: 640, Quartz.kCVPixelBufferHeightKey: 480,
    }
    assert not macos.camera.locked  # or a call that begins could not set the camera
    assert use.trouble() is None
    use.stop()
    assert nothing_is_left(macos)


@pytest.mark.parametrize(
    ("shapes", "size", "seconds", "high"),
    [
        # A pace that is an edge of what the camera can is taken as the camera writes it.
        ([Format(640, 480, 15.0, 30.0)], (640, 480), 1 / 15, 480),
        ([Format(1280, 720), Format(1920, 1080)], (1280, 720), 1 / 15, 360),
        ([Format(320, 240), Format(1280, 720)], (1280, 720), 1 / 15, 360),
        # A camera that cannot be so slow keeps its own pace. The reading can do with any.
        ([Format(640, 480, 30.0, 30.0)], None, None, 480),
    ],
)
def test_it_takes_what_the_camera_has(
    macos: Macos, shapes: list[Format], size: tuple[int, int] | None, seconds: float | None,
    high: int,
) -> None:
    macos.camera.shapes = shapes
    use = opened()
    active = macos.camera.active
    assert (active and active.size) == size
    assert macos.camera.lasting == ([] if seconds is None else pytest.approx([seconds] * 2, rel=1e-5))
    assert macos.outputs[0].settings[Quartz.kCVPixelBufferHeightKey] == high
    use.stop()


def test_a_camera_that_somebody_else_has_locked_is_used_as_it_is(macos: Macos) -> None:
    macos.no_lock = True
    use = opened()
    assert macos.camera.active is None and macos.sessions[0].running
    use.stop()
    assert nothing_is_left(macos)


def test_the_picture_does_not_wander_after_the_face_and_the_choice_is_given_back(
    macos: Macos,
) -> None:
    macos.centre_stage = True
    use = opened()
    assert not macos.centre_stage and macos.control == "app"
    use.stop()
    assert macos.control == "user"  # what the person has chosen counts again


# -- not opening ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ({"isContinuityCamera": True}, "phone"),
        ({"isConnected": False}, "gone"),
        ({"isSuspended": True}, "lid"),
        ({"isInUseByAnotherApplication": True}, "taken"),
    ],
)
def test_what_can_be_seen_before_is_seen_before_the_light_is_on(
    macos: Macos, said: dict[str, bool], why: Lost
) -> None:
    macos.camera.said |= said
    use = Capture(None, time.monotonic)
    with pytest.raises(Trouble) as trouble:
        use.prepare(threading.Event())
    assert trouble.value.what == why
    use.stop()
    assert not macos.sessions


def test_there_may_be_no_camera(macos: Macos, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cameras, "choose", lambda chosen: None)
    with pytest.raises(Trouble) as trouble:
        Capture("gone", time.monotonic).prepare(threading.Event())
    assert trouble.value.what == "none"


def test_a_phone_that_shows_itself_only_when_it_is_open_is_closed_at_once(macos: Macos) -> None:
    macos.once_open = {"isContinuityCamera": True}
    use = Capture(None, time.monotonic)
    use.prepare(threading.Event())
    with pytest.raises(Trouble) as trouble:
        use.start(lambda _: None)
    assert trouble.value.what == "phone"
    use.stop()
    assert nothing_is_left(macos)


@pytest.mark.parametrize(
    "what", ["takes_no_input", "takes_no_output", "no_input", "does_not_run", "start_raises"]
)
def test_whatever_macos_refuses_nothing_is_left_of_it(macos: Macos, what: str) -> None:
    macos.centre_stage = True
    setattr(macos, what, True)
    use = Capture(None, time.monotonic)
    use.prepare(threading.Event())
    with pytest.raises(RuntimeError if what == "start_raises" else Trouble) as trouble:
        use.start(lambda _: None)
    if isinstance(trouble.value, Trouble):
        assert trouble.value.what == "refused"
    use.stop()
    assert nothing_is_left(macos)


# -- the permission --------------------------------------------------------------


def test_with_the_permission_nobody_is_asked(macos: Macos) -> None:
    Capture(None, time.monotonic).prepare(threading.Event())
    assert macos.asked == 0


def test_whoever_has_said_no_is_not_asked_again(macos: Macos) -> None:
    macos.permission = REFUSED
    with pytest.raises(Trouble) as trouble:
        Capture(None, time.monotonic).prepare(threading.Event())
    assert trouble.value.what == "refused" and macos.asked == 0


@pytest.mark.parametrize("answer", [GRANTED, REFUSED])
def test_the_first_time_macos_asks_and_the_answer_counts(macos: Macos, answer: int) -> None:
    macos.permission, macos.answers = NOT_ASKED, answer
    use = Capture(None, time.monotonic)
    if answer == GRANTED:
        use.prepare(threading.Event())
    else:
        with pytest.raises(Trouble):
            use.prepare(threading.Event())
    assert macos.asked == 1


def test_nobody_waits_for_an_answer_that_is_not_needed_any_more(macos: Macos) -> None:
    macos.permission = NOT_ASKED
    enough = threading.Event()
    threading.Timer(0.05, enough.set).start()
    began = time.monotonic()
    Capture(None, time.monotonic).prepare(enough)
    assert time.monotonic() - began < 2.0


# -- while it is open, and the end -----------------------------------------------


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ({"isSuspended": True}, "lid"), ({"isInUseByAnotherApplication": True}, "taken"),
        ({"isConnected": False}, "gone"), ({"isContinuityCamera": True}, "phone"),
    ],
)
def test_it_tells_what_has_become_of_the_camera(
    macos: Macos, said: dict[str, bool], why: Lost
) -> None:
    use = opened()
    macos.camera.said |= said
    assert use.trouble() == why
    use.stop()


def test_a_session_that_macos_has_stopped_is_stopped(macos: Macos) -> None:
    use = opened()
    macos.sessions[0].running = False
    assert use.trouble() == "stopped"
    use.stop()


def test_it_can_be_stopped_twice_and_before_it_was_open(macos: Macos) -> None:
    Capture(None, time.monotonic).stop()
    use = opened()
    use.stop()
    use.stop()
    assert macos.sessions[0].stopped == 1 and nothing_is_left(macos)


# -- the pictures ------------------------------------------------------------------


def sample(luma: np.ndarray, chroma: np.ndarray, at: float) -> Any:
    """What macOS hands over: a real buffer, only that no camera has filled it."""

    high, wide = luma.shape
    shared: dict[Any, Any] = {Quartz.kCVPixelBufferIOSurfacePropertiesKey: {}}
    wrong, picture = Quartz.CVPixelBufferCreate(None, wide, high, F420V, shared, None)
    assert not wrong
    Quartz.CVPixelBufferLockBaseAddress(picture, 0)
    plane_of(picture, 0)[:, :wide], plane_of(picture, 1)[:, :wide] = luma, chroma
    Quartz.CVPixelBufferUnlockBaseAddress(picture, 0)
    wrong, shape = CoreMedia.CMVideoFormatDescriptionCreateForImageBuffer(None, picture, None)
    assert not wrong
    timing = CoreMedia.CMSampleTimingInfo(
        CoreMedia.CMTimeMake(1, PACE), CoreMedia.CMTimeMakeWithSeconds(at, 1_000_000_000),
        CoreMedia.kCMTimeInvalid,
    )
    wrong, made = CoreMedia.CMSampleBufferCreateReadyWithImageBuffer(
        None, picture, shape, timing, None
    )
    assert not wrong
    return made


def planes(high: int = 480, wide: int = 640) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1)
    return (
        rng.integers(0, 256, (high, wide), np.uint8),
        rng.integers(0, 256, (high // 2, wide), np.uint8),
    )


def test_a_picture_of_macos_is_shown_as_it_is_with_the_time_it_was_taken(macos: Macos) -> None:
    luma, chroma = planes()
    kept: list[tuple[float, np.ndarray, np.ndarray]] = []

    def keep(frame: Frame) -> None:
        kept.append((frame.at, frame.luma.copy(), frame.chroma.copy()))

    use = Capture(None, time.monotonic)
    use.prepare(threading.Event())
    use.start(keep)
    delegate, taken = macos.outputs[0].delegate, time.monotonic() - 0.04
    delegate.captureOutput_didOutputSampleBuffer_fromConnection_(
        None, sample(luma, chroma, taken), None
    )
    [(at, bright, colour)] = kept
    assert at == pytest.approx(taken, abs=1e-3)
    assert np.array_equal(bright, luma) and np.array_equal(colour, chroma)
    use.stop()
    delegate.captureOutput_didOutputSampleBuffer_fromConnection_(
        None, sample(luma, chroma, taken + 1), None
    )
    assert len(kept) == 1  # and one that was still under way is not shown any more


def test_a_picture_that_is_too_small_is_not_shown() -> None:
    shown: list[Frame] = []
    frame_of(sample(*planes(240, 320), 1.0), Stamps(time.monotonic), shown.append)
    assert shown == []


# -- the time ---------------------------------------------------------------------


class Two:
    """The clock of whoever uses the camera, and the one of macOS, days behind it."""

    def __init__(self) -> None:
        self.host, self.slept = 1000.0, 12 * 86_400.0

    def stamps(self) -> Stamps:
        return Stamps(lambda: self.host + self.slept, lambda: self.host)


def test_the_time_is_that_of_the_clock_that_was_given_and_not_of_the_arrival() -> None:
    clocks = Two()
    stamps = clocks.stamps()
    for k in range(60):
        taken = 1000.0 + k / 15
        clocks.host = taken + 0.03 + 0.05 * (k % 3)  # it is under way for a moment
        assert stamps.at(taken) == pytest.approx(taken + clocks.slept, abs=1e-6)


def test_after_a_sleep_it_is_measured_anew() -> None:
    clocks = Two()
    stamps = clocks.stamps()
    stamps.at(999.95)
    clocks.slept += 3600.0
    clocks.host = 1001.0
    assert stamps.at(1000.9) == pytest.approx(1000.9 + clocks.slept)


def test_a_camera_with_a_clock_of_its_own_counts_from_when_its_picture_came() -> None:
    clocks = Two()
    stamps = clocks.stamps()
    assert stamps.at(7.0) == pytest.approx(clocks.host + clocks.slept)
    clocks.host += 1.0
    assert stamps.at(8.0) == pytest.approx(clocks.host + clocks.slept)
    clocks.host += 1.0
    assert stamps.at(3.0) == pytest.approx(clocks.host + clocks.slept)  # and it was set


def test_a_picture_without_a_time_was_taken_when_it_came() -> None:
    clocks = Two()
    stamps = clocks.stamps()
    stamps.at(999.95)
    assert stamps.at(float("nan")) == clocks.host + clocks.slept
    assert stamps.at(999.97) == pytest.approx(999.97 + clocks.slept)
