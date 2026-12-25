"""What the three verbs do while the camera is open."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from cortex.services.camera import reading
from cortex.services.camera.answers import Followed, Moment, Reading, Refused, There
from cortex.services.camera.breath import Breath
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

LOOK_AT_A_TIME, FOLLOW_AT_A_TIME = 1.0, 0.2
"""Seconds of pictures in a batch."""
HOPELESS = 10.0
"""Seconds of pictures, and if there was no face in half of them, it is not worth more."""

PULSE_OF, PULSE_EVERY = 60.0, 10.0
"""While somebody breathes along, the pulse of the last minute is read every ten seconds."""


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
