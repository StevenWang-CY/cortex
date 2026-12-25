"""What the four verbs do while the camera is open."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from cortex.services.camera import reading
from cortex.services.camera.answers import (
    Followed,
    Moment,
    Outline,
    Reading,
    Refused,
    Seen,
    There,
    Value,
)
from cortex.services.camera.breath import Breath
from cortex.services.camera.eyes import Face
from cortex.services.camera.rates import Rates, borne_out
from cortex.services.camera.traces import SMALLEST, Traces
from cortex.services.camera.use import Use

GLANCE = 0.13
"""Seconds between two pictures in which somebody is looked for."""
EMPTY = 3
"""So many pictures with enough light and nobody in them, and nobody is there. That takes a
quarter of a second, for some cameras need two seconds until their first picture, and after
three there has to be an answer."""
BLACK = 24.0
"""Of 255, a twentieth of the light of a usual picture. Darker than this is a camera that has
not opened its eyes yet."""

LOOK_AT_A_TIME, FOLLOW_AT_A_TIME, WATCH_AT_A_TIME, SHOW_AT_A_TIME = 1.0, 0.2, 1.0, 0.2
"""Seconds of pictures in a batch. The last is for somebody at work who looks at their own points."""
HOPELESS = 10.0
"""Seconds of pictures, and if there was no face in half of them, it is not worth more."""

PULSE_OF, PULSE_EVERY = 60.0, 10.0
"""While somebody breathes along or works, the pulse of the last minute is read every ten seconds."""

TOLD_EVERY = 5.0
"""Seconds from one word about somebody who works to the next."""
EMPTY_FOR, THEN_EVERY = 10.0, 0.9
"""Seconds without anybody, and after that so many between two pictures: that is enough to see them
come back, and looking for a face in a whole picture takes more than following one."""


def there(use: Use) -> There:
    """Whether somebody is in front of the camera: a face, close enough to sit at this Mac.

    If anything comes in between, nobody can tell.
    """

    use.ring.every = GLANCE
    empty = 0
    try:
        for cuts in use.batches(0.0, settle=0.0):
            picture = cuts[-1]
            light = float(picture.luma[::16, ::16].mean())
            if light < BLACK:
                continue
            faces = use.faces.find(picture.luma, picture.chroma)
            if any(box.width >= SMALLEST for box in faces):
                return "there"
            empty += light >= reading.DARK
            if empty >= EMPTY:
                return "away"
    except Refused:
        pass
    return "cannot tell"


def look(use: Use, seconds: float, earlier: Iterable[float]) -> Reading:
    """The pulse and the breathing of so many seconds.

    It ends as soon as no more can come of it, and the light goes out with it.
    """

    traces = Traces(use.faces)
    begun: float | None = None
    for cuts in use.batches(LOOK_AT_A_TIME):
        use.aim(traces.add(cuts))
        begun = cuts[0].at if begun is None else begun
        if traces.seconds >= seconds:
            break
        if cuts[-1].at - begun >= HOPELESS and traces.with_a_face < traces.frames / 2:
            break
        if max(traces.longest, traces.seconds + use.left) < reading.PULSE_NEEDS:
            break
    use.close()
    said = traces.reading()
    return replace(said, witnessed=borne_out(said.rate, earlier))


def follow(use: Use, tell: Callable[[Moment], None]) -> Followed:
    """Somebody's breath as it happens, and their pulse at the beginning and at the end."""

    breath, rates = Breath(), Rates()
    traces = Traces(use.faces, keep=PULSE_OF, watcher=breath)
    last = -PULSE_EVERY
    use.turn.so_far = lambda why: Followed(*rates.before_and_after(), ended=why)
    try:
        for cuts in use.batches(FOLLOW_AT_A_TIME):
            use.aim(traces.add(cuts))
            now = cuts[-1].at
            if traces.seconds >= reading.PULSE_NEEDS and now - last >= PULSE_EVERY:
                last = now
                if (recent := traces.recent(PULSE_OF)) is not None:
                    said = reading.rate_of_pulse(recent, breathing_slowly=True)
                    rates.add(recent.times[0], recent.times[-1], said)
            tell(Moment(breath.points(), rates.last))
    except Refused as refused:
        return Followed(*rates.before_and_after(), ended=refused.why)
    return Followed(*rates.before_and_after())


def watch(
    use: Use, tell: Callable[[Seen], None], show: Callable[[Outline], None],
    shown: Callable[[], bool], open_eye: float | None = None,
) -> str:
    """Somebody at work. Every few seconds ``tell`` hears what was to be seen of them.

    ``show`` gets the points of their face a few times a second, while ``shown`` says that somebody
    looks at them. ``open_eye`` is that of the last time. The answer is a sentence about why it is
    over, or nothing if its time was.
    """

    def show_them(points: Outline) -> None:
        if shown():
            show(points)

    face = Face(show_them, open_eye)
    traces = Traces(use.faces, keep=PULSE_OF, face=face)
    said = _Said(traces, face)
    try:
        for cuts in use.batches(WATCH_AT_A_TIME):
            use.aim(traces.add(cuts))
            use.at_a_time = SHOW_AT_A_TIME if shown() else WATCH_AT_A_TIME
            seen = said.after(cuts[0].at, cuts[-1].at)
            use.ring.every = THEN_EVERY if said.empty_for(cuts[-1].at) >= EMPTY_FOR else 0.0
            if seen is not None:
                tell(seen)
    except Refused as refused:
        return refused.why
    return ""


class _Said:
    """Turns what the traces hold into a word every few seconds."""

    def __init__(self, traces: Traces, face: Face) -> None:
        self._traces = traces
        self._face = face
        self._since: float | None = None
        """When the seconds began that nobody has heard of yet."""
        self._frames = self._with_a_face = 0
        """Those that somebody has heard of."""
        self._seen_at: float | None = None
        self._read_at = 0.0

    def after(self, first: float, last: float) -> Seen | None:
        """What to say once these pictures are worked on, if it is time to say something."""

        traces = self._traces
        if self._since is None:
            self._since = self._seen_at = self._read_at = first
        faces = traces.with_a_face - self._with_a_face
        if faces or traces.crowded:
            self._seen_at = last
        if last - self._since < TOLD_EVERY - 0.5:
            return None
        frames, crowded = traces.frames - self._frames, traces.crowded
        seconds, self._since = last - self._since, last
        self._frames, self._with_a_face, traces.crowded = traces.frames, traces.with_a_face, False
        pulse, heard, breathing = self._read(last)
        there: float | None = faces / max(frames, 1)
        if crowded:
            there = 1.0  # Whom to follow of two nobody can say, but there was somebody.
        elif not faces and traces.is_dark:
            there = None
        way, lids = self._face.take()
        if crowded:
            way = lids = None
        return Seen(
            at=last, seconds=seconds, there=there, way=way, lids=lids, open_eye=self._face.open,
            pulse=pulse, heard=heard, breathing=breathing, crowded=crowded,
        )

    def empty_for(self, now: float) -> float:
        return 0.0 if self._seen_at is None else now - self._seen_at

    def _read(self, now: float) -> tuple[Value | None, Value | None, Value | None]:
        """The pulse if it is sure, the likeliest one, and the breathing."""

        if now - self._read_at < PULSE_EVERY - 0.5 or self._traces.seconds < reading.PULSE_NEEDS:
            return None, None, None
        if (recent := self._traces.recent(PULSE_OF)) is None:
            return None, None, None
        self._read_at = now
        heard, pulse = reading.pulse_at_work(recent)
        breathing = reading.rate_of_breathing(recent)
        return pulse, heard, breathing if isinstance(breathing, Value) else None
