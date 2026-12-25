"""What the camera can tell, and nobody has to watch for.

======================  ====================================================
:mod:`~.camera`         The one who has it: is somebody there, a look, a breath to follow, and
                        somebody at work.
:mod:`~.answers`        What the answers are.
:mod:`~.allowed`        Whether it may be opened now, and if not, why.
:mod:`~.mac`            What macOS knows about that.
:mod:`~.cameras`        Which cameras there are. Never a phone.
======================  ====================================================

Inside, a frame goes this way: :mod:`~.capture` (AVFoundation) and :mod:`~.session` (how long,
and what has become of it), :mod:`~.frames` (what is needed of it), :mod:`~.faces` (Vision),
:mod:`~.skin`, :mod:`~.chest` and :mod:`~.eyes`, :mod:`~.traces` (what is left of it). At the end
:mod:`~.reading` makes two numbers of that, or :mod:`~.breath` a line, and :mod:`~.minutes` one of many.

No picture is written or sent, and each is gone within two seconds, on a busy Mac within five.
The points of the face go after four. What stays until there is an answer are for every frame
the colours of 70 small patches, a few times a second where the head was and how wide, and how
far the chest went up. Nothing here writes a file or opens a connection, and no log names a
person, a camera or a value.
"""

from cortex.services.camera.allowed import Facts, why_not
from cortex.services.camera.answers import (
    Followed,
    Lids,
    Moment,
    Nothing,
    Outline,
    Point,
    Reading,
    Refused,
    Seen,
    There,
    Value,
)
from cortex.services.camera.camera import Camera

__all__ = [
    "Camera",
    "Facts",
    "Followed",
    "Lids",
    "Moment",
    "Nothing",
    "Outline",
    "Point",
    "Reading",
    "Refused",
    "Seen",
    "There",
    "Value",
    "why_not",
]
