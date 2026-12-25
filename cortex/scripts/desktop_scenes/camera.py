"""The page "Camera", in every state of the contract and in those that no document tells of. The face
in the pictures is nobody's."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from typing import Any, Final

from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.views.settings.camera import CameraPage
from cortex.apps.desktop_shell.views.settings.leaf import WIDEST
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.realtime import Face, LookView, Measured
from cortex.libs.schemas.views import CameraView
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED, Scene, documents
from cortex.scripts.desktop_scenes.settings import AT, calendar, framed
from cortex.services.presentation.words import LOOKED_ON

Then = Callable[[CameraPage], object]
_WORK: Final[dict[str, Any]] = {"look_at_work": True}
_GLANCES: Final[dict[str, Any]] = {"look_if_there": True}
_CHOSEN: Final[dict[str, dict[str, Any]]] = {
    **dict.fromkeys(("forbidden", "not looked yet", "it has looked", "two cameras", "a camera to be chosen"), _GLANCES),
    **dict.fromkeys((
        "it opens", "it sees them", "a day of it", "the first day", "a day of the pulse alone",
        "eyes closed more than usual",
        "looking elsewhere", "the first minutes", "nobody to be seen",
        "too dark to say", "resting", "on a call", "it doesn’t see them", "too dark", "beside a film",
        "paused", "forbidden at work",
    ), _WORK),
}
"""What somebody has chosen, where the document follows from that."""
_JUST_NOW = AT - 240_000
LOOKS: Final = {
    "after a look": LookView(
        at=_JUST_NOW, pulse=Measured(value=71.6, sure=0.97, witnessed=True),
        breathing=Measured(value=14.2, sure=0.84),
    ),
    "a first look": LookView(
        at=_JUST_NOW, pulse=Measured(value=71.6, sure=0.97), breathing=Measured(value=14.2, sure=0.95)
    ),
    "a look that saw little": LookView(
        at=_JUST_NOW, pulse=Measured(why="too dark"), breathing=Measured(why="no shoulders")
    ),
    "looking": LookView(until=AT + 42_000),
    "no look now": LookView(refused="you are on a call"),
    "no look without macOS": LookView(refused="macOS doesn’t let Cortex use the camera", by_macos=True),
}


def nobodys_face(*, turned: float = 0.0) -> list[tuple[int, int]]:
    """76 points in the order of Vision, made up by hand. ``turned``: by so much to the side."""

    half = [
        (-1.0, -0.05), (-0.99, 0.15), (-0.96, 0.34), (-0.9, 0.53), (-0.8, 0.71), (-0.66, 0.87),
        (-0.47, 1.0), (-0.25, 1.08),
    ]
    mouth = [
        (-0.32, 0.72), (-0.24, 0.685), (-0.15, 0.655), (-0.06, 0.64), (0.0, 0.652), (0.06, 0.64),
        (0.15, 0.655), (0.24, 0.685), (0.32, 0.72), (0.22, 0.765), (0.11, 0.79), (0.0, 0.797),
        (-0.11, 0.79), (-0.22, 0.765),
    ]
    eye = [(-0.18, 0.01), (0.18, 0.01), (-0.07, 0.075), (0.07, 0.075), (-0.08, -0.085), (0.08, -0.085), (0.0, -0.005)]
    brow = [(-0.75, -0.24), (-0.5, -0.335), (-0.23, -0.275), (-0.23, -0.315), (-0.5, -0.395), (-0.75, -0.28)]
    points = [
        *((x - 0.45, y) for x, y in eye), *((x + 0.45, y) for x, y in eye),
        *brow, *((-x, y) for x, y in brow),
        *mouth, *[(0.0, 0.72)] * 6,
        (0.0, 0.02), (0.02, 0.15), (0.035, 0.28), (0.04, 0.39),
        (0.16, 0.44), (0.08, 0.48), (0.0, 0.495), (-0.08, 0.48), (-0.16, 0.44), (0.17, 0.38), (-0.17, 0.38),
        *[(0.0, 0.42)] * 2,
        *half, (0.0, 1.11), *((-x, y) for x, y in reversed(half)),
    ]
    # What is nearer to the camera goes further to the side.
    return [
        (round(320 + 108 * (x + turned * (1 - x * x))), round(178 + 112 * y)) for x, y in points
    ]


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], QWidget]] = {
        **{state: partial(page_of, state, **_CHOSEN.get(state, {})) for state in documents("camera")},
        "before the first document": partial(page_of, None, then=_wait),
        "not running": partial(page_of, None, running=False),
        "others look on": partial(page_of, CameraView(rev=1, title=LOOKED_ON[0], text=LOOKED_ON[1])),
        "the camera opens for a look": partial(page_of, "closed", then=lambda page: page.look.button.click()),
        **{state: partial(page_of, "closed", then=_look(view)) for state, view in LOOKS.items()},
        "which camera": partial(page_of, "two cameras", then=_which, **_GLANCES),
        "forbidden, and not wanted": partial(page_of, "forbidden"),
        "as small as it gets": partial(page_of, "it sees them", size=SettingsPage.LEAST, **_WORK),
        "large": partial(page_of, "it sees them", size=(1500, 900), **_WORK),
        "long words": partial(page_of, _in(LONG), **_WORK),
        "Chinese words": partial(page_of, _in(CHINESE), **_WORK),
    }
    for name, build in ways.items():
        yield Scene(f"camera, {name}", build, view=True)


def view_of(state: str, **other: object) -> CameraView:
    return CameraView.model_validate(documents("camera")[state]).model_copy(update=other)


def page_of(
    state: str | CameraView | None, *, running: bool = True, size: tuple[int, int] | None = None,
    then: Then = lambda page: None, **chosen: Any,
) -> QWidget:
    """``state`` is one of the contract, a document of its own, or nothing yet."""

    store = Store()
    store.hear({"settings": chosen})
    if not running:
        store.lose(STOPPED)
    page = CameraPage(store, calendar=calendar, clock=lambda: AT)
    window = framed("camera", page, store, size)
    window.show()
    while not page.seen.now:
        QApplication.processEvents()
    if state is not None:
        view = view_of(state) if isinstance(state, str) else state
        page.apply(view)
        if view.open and view.seen and len(view.seen) > 1:
            away = "elsewhere" in view.seen[0].said
            page.apply_face(Face(points=nobodys_face(turned=0.32 if away else 0.0)))
    then(page)
    # Time stands still in a picture.
    page.look._second.stop()
    for still in (page.sight.face._walk, page.sight.face._late):
        still.stop()
    page.sight.face._there.jump(1.0)
    page.sight.face._go(1.0)
    if size is None:
        window.resize(window.width(), max(SettingsPage.LEAST[1], page.column.heightForWidth(WIDEST)))
    return window


def _look(view: LookView) -> Then:
    def ask_and_answer(page: CameraPage) -> None:
        page.look.button.click()
        page.apply_look(view)

    return ask_and_answer


def _which(page: CameraPage) -> None:
    assert page.cameras.which is not None
    page.cameras.which.open()


def _wait(page: CameraPage) -> None:
    page._first.begin()
    page._first.notice()


def _in(words: str) -> CameraView:
    names = [{"id": "one", "name": words, "chosen": True}, {"id": "other", "name": f"{words} 2"}]
    view = view_of("it sees them", title=words, text=words)
    look = view.look.model_validate({"note": words, "cameras": names})
    return view.model_copy(update={"look": look})


__all__ = ["nobodys_face", "page_of", "scenes", "view_of"]
