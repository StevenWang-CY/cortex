"""The camera through AVFoundation: 640 x 480, fifteen pictures a second, in its own format.

Everything about macOS that a session needs is in here, and nothing else. What the headers
promise is written down where it is relied on.
"""

from __future__ import annotations

import ctypes
import math
import threading
import time
from collections.abc import Callable
from functools import cache
from typing import Any

import AVFoundation as AV
import CoreMedia
import Foundation
import objc
import Quartz

from cortex.services.camera import cameras
from cortex.services.camera.frames import SIDE, Frame
from cortex.services.camera.planes import F420V, plane_of
from cortex.services.camera.session import Lost, Trouble

WIDTH, HEIGHT = 640, 480
"""Pixels. The smallest format that a Mac's camera has. A larger one tells no more."""
PACE = 15
"""Pictures a second, and neither more nor less. The light of a lamp trembles 100 or 120
times a second. At exactly 15 that looks like 5 a second or like nothing, and near 24 or 25
it could look like a heart."""

ANSWER = 90.0
"""Seconds that somebody has to answer the question whether Cortex may use the camera."""


class Capture:
    """One ``AVCaptureSession``. It is used once. ``now`` is the clock of its frames."""

    def __init__(self, chosen: str | None, now: Callable[[], float], pace: int = PACE) -> None:
        self._chosen = chosen
        self._now = now
        self._pace = pace
        self._device: Any = None
        self._session: Any = None
        self._output: Any = None
        self._delegate: Any = None
        self._restore: Callable[[], None] = _nothing

    def prepare(self, enough: threading.Event) -> None:
        with objc.autorelease_pool():
            _wait_for_permission(enough)
            self._device = cameras.choose(self._chosen)
            if (what := self.trouble()) is not None:
                raise Trouble(what)

    def start(self, deliver: Callable[[Frame], None]) -> None:
        with objc.autorelease_pool():
            device, shape = self._device, _smallest(self._device, self._pace)
            session = self._session = AV.AVCaptureSession.alloc().init()
            session.beginConfiguration()
            try:
                self._configure(session, device, shape, deliver)
            finally:
                session.commitConfiguration()
            self._restore = _hold_the_picture_still()
            # A session sets the camera as its preset wants when it starts, unless the camera
            # is locked. The lock is not kept, or a call that begins could not set it either.
            locked, _ = device.lockForConfiguration_(None)
            try:
                if locked and shape is not None:
                    _set(device, shape, _pace(shape, self._pace))
                session.startRunning()
            finally:
                if locked:
                    device.unlockForConfiguration()
            if (what := self.trouble()) is not None:
                raise Trouble("refused" if what == "stopped" else what)

    def trouble(self) -> Lost | None:
        with objc.autorelease_pool():
            device, session = self._device, self._session
            if device is None:
                return "none"
            if cameras.of_a_phone(device):
                return "phone"
            if not device.isConnected():
                return "gone"
            if device.isSuspended():
                return "lid"
            if device.isInUseByAnotherApplication():
                return "taken"
            if session is not None and not session.isRunning():
                return "stopped"
            return None

    def stop(self) -> None:
        with objc.autorelease_pool():
            session, output = self._session, self._output
            self._session = self._output = None
            try:
                if session is not None:
                    session.stopRunning()
                    for each in list(session.inputs() or ()):
                        session.removeInput_(each)
            finally:
                if output is not None:
                    output.setSampleBufferDelegate_queue_(None, None)
                if self._delegate is not None:
                    self._delegate.deliver = _drop
                self._delegate = self._device = None
                self._restore()
                self._restore = _nothing

    def _configure(
        self, session: Any, device: Any, shape: Any, deliver: Callable[[Frame], None]
    ) -> None:
        if session.canSetSessionPreset_(AV.AVCaptureSessionPreset640x480):
            session.setSessionPreset_(AV.AVCaptureSessionPreset640x480)
        source, _ = AV.AVCaptureDeviceInput.deviceInputWithDevice_error_(device, None)
        if source is None or not session.canAddInput_(source):
            raise Trouble("refused")
        session.addInput_(source)
        output = self._output = AV.AVCaptureVideoDataOutput.alloc().init()
        output.setAlwaysDiscardsLateVideoFrames_(True)
        output.setVideoSettings_(
            {
                Quartz.kCVPixelBufferPixelFormatTypeKey: F420V,
                Quartz.kCVPixelBufferWidthKey: WIDTH,
                Quartz.kCVPixelBufferHeightKey: _height(shape),
            }
        )
        self._delegate = _delegate_class().alloc().init()
        self._delegate.stamps = Stamps(self._now)
        self._delegate.deliver = deliver
        output.setSampleBufferDelegate_queue_(self._delegate, _queue())
        if not session.canAddOutput_(output):
            raise Trouble("refused")
        session.addOutput_(output)


class Stamps:
    """When a picture was taken, on the clock of whoever uses the camera.

    The camera stamps its pictures on the clock of ``time.monotonic``, which stands still
    while the Mac sleeps. How far the two are apart is measured with the first picture, and
    again if they do not agree any more. A camera that counts on a clock of its own does not
    tell how long a picture was under way. Then it counts from the moment at which it came.
    """

    AGREE = 1.0
    """Seconds. No picture is under way for so long."""

    def __init__(
        self, now: Callable[[], float], host: Callable[[], float] = time.monotonic
    ) -> None:
        self._now = now
        self._host = host
        self._apart = math.inf

    def at(self, stamp: float) -> float:
        now, late = self._now(), self._host() - stamp
        if not math.isfinite(stamp):
            return now
        if abs(now - stamp - self._apart) > self.AGREE:
            self._apart = now - stamp - (late if 0 <= late <= self.AGREE else 0.0)
        return stamp + self._apart


def frame_of(sample: Any, stamps: Stamps, deliver: Callable[[Frame], None]) -> None:
    """Show the picture in this buffer to ``deliver``. Nothing is copied."""

    picture = CoreMedia.CMSampleBufferGetImageBuffer(sample)
    if picture is None or Quartz.CVPixelBufferGetPixelFormatType(picture) != F420V:
        return
    wide, high = Quartz.CVPixelBufferGetWidth(picture), Quartz.CVPixelBufferGetHeight(picture)
    if wide < SIDE or high < SIDE:
        return
    stamp = CoreMedia.CMTimeGetSeconds(CoreMedia.CMSampleBufferGetPresentationTimeStamp(sample))
    at = stamps.at(float(stamp))
    if Quartz.CVPixelBufferLockBaseAddress(picture, Quartz.kCVPixelBufferLock_ReadOnly):
        return
    try:
        luma = plane_of(picture, 0)[:, :wide]
        chroma = plane_of(picture, 1)[:, :wide]
        deliver(Frame(at, luma, chroma))
    finally:
        Quartz.CVPixelBufferUnlockBaseAddress(picture, Quartz.kCVPixelBufferLock_ReadOnly)


@cache
def _delegate_class() -> Any:
    """Objective-C knows every class by its name, so there can be only one of this."""

    protocol = objc.protocolNamed("AVCaptureVideoDataOutputSampleBufferDelegate")

    class CortexCameraFrames(  # type: ignore[call-arg]
        Foundation.NSObject, protocols=[protocol]  # type: ignore[misc]
    ):
        def init(self) -> Any:
            self = objc.super(CortexCameraFrames, self).init()
            if self is not None:
                self.deliver = _drop
                self.stamps = Stamps(time.monotonic)
            return self

        def captureOutput_didOutputSampleBuffer_fromConnection_(
            self, output: Any, sample: Any, connection: Any
        ) -> None:
            with objc.autorelease_pool():
                frame_of(sample, self.stamps, self.deliver)

    return CortexCameraFrames


def _queue() -> Any:
    """A queue that hands over one picture at a time. A session accepts no other kind. The
    work on the pictures is done elsewhere."""

    system = ctypes.CDLL(None)
    create = system.dispatch_queue_create
    create.restype = ctypes.c_void_p
    create.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
    made = create(b"cortex.camera", None)
    queue = objc.objc_object(c_void_p=made)
    # Python holds it now, and what the making of it held is given back.
    system.dispatch_release(ctypes.c_void_p(made))
    return queue


def _smallest(device: Any, pace: int) -> Any | None:
    """The camera's own format of 640 x 480, or the next larger one if it has none."""

    def size(shape: Any) -> tuple[int, int]:
        of = CoreMedia.CMVideoFormatDescriptionGetDimensions(shape.formatDescription())
        return int(of.width), int(of.height)

    enough = [
        shape for shape in device.formats()
        if size(shape)[0] >= WIDTH and size(shape)[1] * WIDTH // size(shape)[0] >= SIDE
        and _pace(shape, pace) is not None
    ]
    return min(enough, key=lambda shape: size(shape)[0] * size(shape)[1], default=None)


def _height(shape: Any | None) -> int:
    """How high its picture is when it is ``WIDTH`` wide."""

    if shape is None:
        return HEIGHT
    of = CoreMedia.CMVideoFormatDescriptionGetDimensions(shape.formatDescription())
    return int(round(WIDTH * of.height / of.width / 2)) * 2


def _pace(shape: Any, pace: int) -> Any | None:
    """How long a picture lasts at this pace, as the format itself puts it."""

    for each in shape.videoSupportedFrameRateRanges():
        # Its own way to write 1/30 and 1/15. The camera refuses what is off by a billionth.
        if abs(each.maxFrameRate() - pace) < 0.5:
            return each.minFrameDuration()
        if abs(each.minFrameRate() - pace) < 0.5:
            return each.maxFrameDuration()
        if each.minFrameRate() < pace < each.maxFrameRate():
            return CoreMedia.CMTimeMake(1, pace)
    return None


def _set(device: Any, shape: Any, lasts: Any) -> None:
    device.setActiveFormat_(shape)
    device.setActiveVideoMinFrameDuration_(lasts)
    device.setActiveVideoMaxFrameDuration_(lasts)


def _hold_the_picture_still() -> Callable[[], None]:
    """Switch Center Stage off for this program, and return what gives it back.

    It lets the picture wander after the face, and then the chest seems to breathe. Other
    programs, and what the person has chosen for them, stay as they are.
    """

    camera = AV.AVCaptureDevice
    if not (hasattr(camera, "isCenterStageEnabled") and camera.isCenterStageEnabled()):
        return _nothing
    camera.setCenterStageControlMode_(AV.AVCaptureCenterStageControlModeApp)
    camera.setCenterStageEnabled_(False)
    return lambda: camera.setCenterStageControlMode_(AV.AVCaptureCenterStageControlModeUser)


def _wait_for_permission(enough: threading.Event) -> None:
    """Let macOS ask the person if it has never done so, and wait for the answer."""

    camera, video = AV.AVCaptureDevice, AV.AVMediaTypeVideo
    if camera.authorizationStatusForMediaType_(video) == AV.AVAuthorizationStatusNotDetermined:
        answered = threading.Event()
        camera.requestAccessForMediaType_completionHandler_(video, lambda _: answered.set())
        until = time.monotonic() + ANSWER
        while time.monotonic() < until and not (answered.wait(0.2) or enough.is_set()):
            pass
    if enough.is_set():
        return
    if camera.authorizationStatusForMediaType_(video) != AV.AVAuthorizationStatusAuthorized:
        raise Trouble("refused")


def _nothing() -> None:
    pass


def _drop(_: Frame) -> None:
    pass
