"""One use of the camera, as the work on its pictures sees it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from cortex.services.camera.allowed import why_not
from cortex.services.camera.answers import Refused
from cortex.services.camera.frames import Cut, Frame, Ring, Window
from cortex.services.camera.session import Lost, Patience, Session

if TYPE_CHECKING:
    from cortex.services.camera.camera import Camera, Turn

SETTLE = 2.0
"""Seconds of pictures that are thrown away, until the camera has found the right light."""
ASK = 0.9
"""Seconds from one time to the next at which it is asked whether the camera may be open: a
little less than a batch lasts, so that it is asked with every one."""
SELDOM = 4.9
"""The same for whoever is watched for hours. A pause and a closed lid end that at once by
themselves."""
JUST_NOW = 3.0
"""Seconds. macOS may go on saying for so long that a camera is in use after Cortex has
released it."""

_LOST: dict[Lost, str] = {
    "none": "This Mac has no camera of its own.",
    "phone": "Cortex doesn’t use the camera of a phone.",
    "refused": "macOS doesn’t let Cortex use the camera.",
    "lid": "The lid was closed.",
    "taken": "Another program has taken the camera.",
    "gone": "The camera was unplugged.",
    "stopped": "macOS has stopped the camera.",
    "silent": "The camera sends no picture.",
    "broken": "The camera could not be used.",
    "unread": "This Mac is too busy.",
}
"""What the person is told. It is not lost if its time is over or if somebody has closed it."""


class Use:
    """The camera is open for one turn, at most for ``longest`` seconds.

    What takes time and needs no camera is done before it opens: whether it is allowed, and
    making Vision ready.
    """

    def __init__(self, turn: Turn, camera: Camera, longest: float) -> None:
        self.turn = turn
        self._now = camera.now
        self._facts = camera.facts
        self._asked_for = turn.verb in ("look", "follow")
        self._ask_every = SELDOM if turn.verb == "watch" else ASK
        self.at_a_time = 0.0
        """Seconds of pictures in a batch."""
        self._check(is_open=camera.had_it_just_now(JUST_NOW))
        self.faces = camera.hardware.faces()
        self.ring = Ring()
        self._session = Session(
            camera.hardware.device(camera.chosen(), camera.now),
            self._keep,
            longest=longest,
            clock=camera.now,
            ended=self._over,
            patience=camera.patience or Patience(),
        )
        self._until = camera.now() + longest
        camera.open(turn, self._session)

    @property
    def left(self) -> float:
        """Seconds until its time is over."""

        return self._until - self._now()

    def aim(self, window: Window | None) -> None:
        """Say how the next frames are to be cut."""

        self.ring.window = window

    def batches(self, long: float, *, settle: float = SETTLE) -> Iterator[list[Cut]]:
        """The frames as they come, so many seconds at a time, until the time is over. Whoever works
        on them can change how many while they do, with ``at_a_time``.

        It raises :class:`Refused` if the camera is lost, is not allowed to be open any more,
        or was closed by somebody.
        """

        first: float | None = None
        self.at_a_time = long
        while True:
            cuts = self.ring.take(self.at_a_time, ASK)
            if self.turn.ended is not None:
                raise Refused(self.turn.ended)
            lost = self._session.lost
            if lost in _LOST:
                raise Refused(_LOST[lost])
            if lost is not None:
                return
            if self._now() - self._asked >= self._ask_every:
                self._check(is_open=True)
            if first is None and cuts:
                first = cuts[0].at
            cuts = [cut for cut in cuts if not 0 <= cut.at - (first or 0.0) < settle]
            if cuts:
                yield cuts

    def close(self) -> None:
        """The light may go out. Nothing more is needed of the camera."""

        self._session.close()

    def _keep(self, frame: Frame) -> bool:
        """The camera's thread brings a frame. Say whether anybody wants another."""

        return self.turn.is_waited_for() and self.ring.put(frame)

    def _over(self) -> None:
        """The light is out. If the camera was lost, whoever waits hears it from here, for the
        work may stand still."""

        self.ring.close()
        if self._session.lost in _LOST:
            self.turn.end(_LOST[self._session.lost], told=True)

    def _check(self, *, is_open: bool) -> None:
        self._asked = self._now()
        why = why_not(self._facts, asked_for=self._asked_for, is_open=is_open)
        if why is not None:
            raise Refused(why)
