"""The pictures in the documentation show what the code does today."""

from __future__ import annotations

from cortex.scripts.pictures.__main__ import outputs
from cortex.scripts.pictures.ink import is_current
from cortex.scripts.pictures.protocol import SCENES, the_lid
from cortex.scripts.pictures.undo import overtaken


def test_the_pictures_are_up_to_date() -> None:
    stale = [path.name for path, text in outputs().items() if not is_current(path, text)]
    assert not stale, "run python -m cortex.scripts.pictures and look at the difference"


def test_only_a_mistake_has_a_highlight() -> None:
    for scene in SCENES.values():
        assert scene(True).highlight is not None and scene(False).highlight is None


def test_two_speak_at_once_only_with_the_mistake() -> None:
    for mistake in (True, False):
        strokes = the_lid(mistake).strokes
        overlap = [
            min(end, other_end) - max(start, other_start)
            for start, end in strokes["mac1"].spans
            for other_start, other_end in strokes["mac2"].spans
        ]
        assert (max(overlap) > 0) is mistake


def test_a_page_stands_open_only_with_the_mistake() -> None:
    assert overtaken(True).strokes["browser"].spans and overtaken(True).highlight
    assert not overtaken(False).strokes["browser"].spans and not overtaken(False).highlight
