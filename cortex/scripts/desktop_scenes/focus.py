"""The page "Focus and strain", in every state of the contract and in those that no document tells of."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from typing import Any, Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.settings.focus import FocusPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import FocusView, HardRow, Tick
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED, Scene, documents
from cortex.scripts.desktop_scenes.settings import framed
from cortex.services.presentation.words import LOOKED_ON

Then = Callable[[FocusPage], object]
_CHOSEN: Final[dict[str, dict[str, Any]]] = {
    "it has looked": {"look_if_there": True},
    "the camera is forbidden": {"look_if_there": True},
    "two cameras": {"look_if_there": True},
    "a camera to be chosen": {"look_if_there": True},
    "switched off": {"keyboard_and_mouse": False},
}
"""What somebody has chosen, where the document follows from that."""


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], QWidget]] = {
        **{state: partial(page_of, state, **_CHOSEN.get(state, {})) for state in documents("focus")},
        "before the first document": partial(page_of, None, then=_wait),
        "not running": partial(page_of, None, running=False),
        "others look on": partial(page_of, FocusView(rev=1, title=LOOKED_ON[0], text=LOOKED_ON[1])),
        "waiting for an answer": partial(page_of, "with one thing", then=_say_so),
        "not taken": partial(page_of, "with one thing", then=_in_vain),
        "forget it": partial(page_of, "with one thing", then=lambda page: page.forget.ask.open()),
        "forgotten": partial(page_of, "nothing yet", then=lambda page: page.apply_forgotten(True)),
        "which camera": partial(page_of, "two cameras", then=_which, look_if_there=True),
        "forbidden, and not wanted": partial(page_of, "the camera is forbidden"),
        "by twelve hours": partial(page_of, _by_twelve()),
        "as small as it gets": partial(page_of, "with one thing", size=SettingsPage.LEAST),
        "large": partial(page_of, "with one thing", size=(1500, 900)),
        "long words": partial(page_of, _in(LONG), look_if_there=True),
        "Chinese words": partial(page_of, _in(CHINESE), look_if_there=True),
        "Chinese words, as small as it gets": partial(
            page_of, _in(CHINESE), look_if_there=True, size=SettingsPage.LEAST
        ),
    }
    for name, build in ways.items():
        yield Scene(f"focus, {name}", build, view=True)


def view_of(state: str, **other: object) -> FocusView:
    return FocusView.model_validate(documents("focus")[state]).model_copy(update=other)


def page_of(
    state: str | FocusView | None, *, running: bool = True, size: tuple[int, int] | None = None,
    then: Then = lambda page: None, **chosen: Any,
) -> QWidget:
    """``state`` is one of the contract, a document of its own, or nothing yet."""

    store = Store()
    store.hear({"settings": chosen})
    if not running:
        store.lose(STOPPED)
    page = FocusPage(store)
    if state is not None:
        page.apply(view_of(state) if isinstance(state, str) else state)
    then(page)
    return framed("focus", page, store, size)


def _say_so(page: FocusPage) -> None:
    page.hard.press.click()
    page.hard.press.notice()


def _wait(page: FocusPage) -> None:
    page._first.begin()
    page._first.notice()


def _in_vain(page: FocusPage) -> None:
    page.hard.press.click()
    for waiting in page.findChildren(Waiting):
        waiting.give_up()


def _which(page: FocusPage) -> None:
    assert page.cameras.which is not None
    page.cameras.which.open()


def _by_twelve() -> FocusView:
    view = view_of("with one thing")
    assert view.usual is not None
    hours = ("8 am", "10 am", "noon", "2 pm", "4 pm", "6 pm")
    ticks = tuple(Tick(at=tick.at, label=label) for tick, label in zip(view.usual.ticks, hours, strict=True))
    return view.model_copy(update={"usual": view.usual.model_copy(update={"ticks": ticks})})


def _in(words: str) -> FocusView:
    """Every sentence as long as it could be, or in another script."""

    two = view_of("two cameras").look
    assert two is not None
    cameras = tuple(camera.model_copy(update={"name": words}) for camera in two.cameras)
    return view_of(
        "with one thing", title=f"{words}。" if words == CHINESE else f"{words}.", text=words, silent=words,
        connect=words, hard=HardRow(text=words, label=words),
        look=two.model_copy(update={"note": words, "cameras": cameras}),
    )
