"""What the camera can tell, and nobody has to watch for.

======================  ====================================================
:mod:`~.camera`         The one who has it: is somebody there, a look, a breath to follow.
:mod:`~.answers`        What the answers are.
:mod:`~.allowed`        Whether it may be opened now, and if not, why.
:mod:`~.mac`            What macOS knows about that.
:mod:`~.cameras`        Which cameras there are. Never a phone.
======================  ====================================================

Inside, a frame goes this way: :mod:`~.capture` (AVFoundation) and :mod:`~.session` (how long,
and what has become of it), :mod:`~.frames` (what is kept, for a second and a half),
:mod:`~.faces` (Vision), :mod:`~.skin` and :mod:`~.chest`, :mod:`~.traces` (what is left of
it). At the end :mod:`~.reading` makes two numbers of that, or :mod:`~.breath` a line.

No picture is kept, written or sent, and no feature of a face either. Nothing here writes a
file or opens a connection, and no log names a person, a camera or a value.
"""

from cortex.services.camera.allowed import Facts, why_not
from cortex.services.camera.answers import (
    Followed,
    Moment,
    Nothing,
    Point,
    Reading,
    Refused,
    There,
    Value,
)
from cortex.services.camera.camera import Camera

__all__ = [
    "Camera",
    "Facts",
    "Followed",
    "Moment",
    "Nothing",
    "Point",
    "Reading",
    "Refused",
    "There",
    "Value",
    "why_not",
]
