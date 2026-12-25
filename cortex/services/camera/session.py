"""One use of one camera, from the moment it opens until it is released.

A thread of its own does everything with the camera: it opens it, looks once a second what
has become of it, and releases it. So whoever has opened it also releases it, whatever goes
wrong elsewhere, and also if it is enough before the opening is through. It has a time limit
of its own as well, and with every frame it hears whether anybody wants another one. Nobody
has to remember to switch the light off, and nobody who stands still keeps it on.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as NotYet
from dataclasses import dataclass
from typing import Literal, Protocol

from cortex.services.camera.frames import Frame

logger = logging.getLogger(__name__)

OPEN_FOR = "The camera was open for %.1f s"
UNUSABLE = "The camera could not be used: %s"
"""One of the two stands in the log after each use. The check of a finished app looks for them."""

Lost = Literal[
    "none", "phone", "refused", "lid", "taken", "gone", "stopped", "silent", "broken", "unread",
    "over", "closed",
]
"""What has become of the camera. ``none``: there is none. ``phone``: it turned out to be one
of a phone. ``refused``: macOS does not give it. ``taken``: another program uses it.
``gone``: it was unplugged. ``stopped``: macOS has stopped it, for example because the Mac
went to sleep. ``silent``: it runs and sends no pictures. ``unread``: nobody wants its
pictures any more. ``over``: its time is. ``closed``: somebody has closed it."""


class Trouble(Exception):
    """The camera cannot be had, or not any more."""

    def __init__(self, what: Lost) -> None:
        super().__init__(what)
        self.what = what


class Device(Protocol):
    """A camera, as macOS offers it. One thread does everything with it. The first two raise
    :class:`Trouble` if it cannot be had."""

    def prepare(self, enough: threading.Event) -> None:
        """Whatever takes time and does not switch the light on. The person may have to be
        asked for the permission. If ``enough`` is set meanwhile, nobody waits for it."""

    def start(self, deliver: Callable[[Frame], None]) -> None:
        """Open it. This returns when it runs. The frames come from another thread."""

    def trouble(self) -> Lost | None:
        """What has become of it since."""

    def stop(self) -> None:
        """Release it, whatever state it is in. Afterwards no frame comes any more."""


@dataclass(frozen=True, slots=True)
class Patience:
    """Seconds."""

    first: float = 5.0
    """for the first frame. A MacBook's camera takes up to two."""
    next: float = 2.0
    """for each one after that"""
    look: float = 1.0
    """from one look at the camera to the next"""


def _wants_none(_: Frame) -> bool:
    return False


def _nothing() -> None:
    pass


class Session:
    """The camera is open from :meth:`open` until :meth:`close`, at most for ``longest``.

    ``sink`` gets every frame, on the camera's own thread, and says whether it wants another.
    ``ended`` is called once, when the camera is released, whoever has ended it. By then
    ``lost`` says why. After that the session holds on to neither.

    ``clock`` counts in seconds and goes on while the Mac sleeps: whoever closes the lid does
    not find the camera open when they come back.
    """

    def __init__(
        self,
        device: Device,
        sink: Callable[[Frame], bool],
        *,
        longest: float,
        clock: Callable[[], float],
        ended: Callable[[], None] = _nothing,
        patience: Patience = Patience(),
    ) -> None:
        self.lost: Lost | None = None
        self.released: Future[None] = Future()
        self.released.set_running_or_notify_cancel()  # and nobody who waits for it can cancel it
        self._device = device
        self._sink = sink
        self._longest = longest
        self._ended = ended
        self._patience = patience
        self._clock = clock
        self._enough = threading.Event()
        self._why: Lost | None = None
        """Why it is enough. The first who says so knows it best."""
        self._begun: float | None = None
        self._released_at: float | None = None
        self._frame_at: float | None = None
        self._shape: tuple[int, ...] | None = None
        self._other_shape = False
        self._gate = threading.Lock()
        self._over = False
        self._delivering: int | None = None

    def open(self) -> None:
        """Begin to open it. This comes back at once."""

        try:
            threading.Thread(target=self._own, name="camera", daemon=True).start()
        except RuntimeError:  # There is no thread to be had, so nothing was opened.
            self._is_over("broken")
            raise

    def close(self, within: float = 0.0) -> bool:
        """It is enough. Say whether the camera is released, after at most ``within`` seconds.

        The release goes on if it takes longer. This can be called at any time, by anybody,
        any number of times, also by the sink, which cannot wait for its own end.
        """

        self._end("closed")
        if self._delivering == threading.get_ident():
            within = 0.0
        try:
            self.released.result(within)
        except NotYet:
            return False
        return True

    def had_it(self, ago: float) -> bool:
        """Whether the camera was still Cortex's own so many seconds ago."""

        if self._released_at is None:
            return True
        if self._begun is None or self.lost == "taken":
            return False
        return self._clock() - self._released_at < ago

    def _end(self, why: Lost) -> None:
        if not self._enough.is_set():
            self._why = why
        self._enough.set()

    # -- the thread that has the camera --------------------------------------

    def _own(self) -> None:
        lost: Lost = "closed"
        try:
            self._device.prepare(self._enough)
            if not self._enough.is_set():
                self._begun = self._clock()
                self._device.start(self._deliver)
                lost = self._watch(self._begun)
        except Trouble as trouble:
            lost = trouble.what
        except Exception as error:
            # What macOS says may name the camera, so only the kind of the error is kept.
            logger.warning(UNUSABLE, type(error).__name__)
            lost = "broken"
        self._is_over(lost)

    def _is_over(self, lost: Lost) -> None:
        # If somebody has closed it, what went wrong after that is only what came of it.
        self._end(lost)
        self.lost = self._why
        self._tell(self._device.stop)
        # Once a frame that is on its way has been handed over, there is no other.
        with self._gate:
            self._over = True
        self._released_at = self._clock()
        if self._begun is not None:
            logger.info(OPEN_FOR, self._released_at - self._begun)
        self.released.set_result(None)
        self._tell(self._ended)
        # Behind them are pictures of a face, and a session is remembered longer than those.
        self._sink, self._ended = _wants_none, _nothing

    def _watch(self, begun: float) -> Lost:
        """Wait until it is enough, and look now and then what has become of the camera."""

        until = begun + self._longest
        while not self._enough.wait(min(self._patience.look, max(0.0, until - self._clock()))):
            now, last = self._clock(), self._frame_at
            if now >= until:
                return "over"
            if (what := self._device.trouble()) is not None:
                return what
            if self._other_shape:
                return "taken"
            since, patience = (
                (now - begun, self._patience.first) if last is None
                else (now - last, self._patience.next)
            )
            if since > patience:
                return "silent"
        return "closed"

    def _tell(self, what: Callable[[], None]) -> None:
        try:
            what()
        except Exception as error:
            logger.warning("The end of a use of the camera failed: %s", type(error).__name__)

    # -- the thread of the camera --------------------------------------------

    def _deliver(self, frame: Frame) -> None:
        with self._gate:
            if self._over or self._enough.is_set():
                return
            # Another program can set the camera to another picture for everybody.
            if self._shape is None:
                self._shape = frame.luma.shape
            if frame.luma.shape != self._shape:
                self._other_shape = True
                return
            self._frame_at = self._clock()
            self._delivering = threading.get_ident()
            try:
                if not self._sink(frame):
                    self._end("unread")
            finally:
                self._delivering = None

