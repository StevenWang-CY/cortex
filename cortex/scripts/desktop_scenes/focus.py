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
from cortex.libs.schemas.views import FocusView, HowRow, Tick, Word
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED, Scene, documents
from cortex.scripts.desktop_scenes.settings import framed
from cortex.services.presentation.words import LOOKED_ON

Then = Callable[[FocusPage], object]
_CHOSEN: Final[dict[str, dict[str, Any]]] = {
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
        "by twelve hours": partial(page_of, _by_twelve()),
        "as small as it gets": partial(page_of, "with one thing", size=SettingsPage.LEAST),
        "large": partial(page_of, "with one thing", size=(1500, 900)),
        "long words": partial(page_of, _in(LONG)),
        "Chinese words": partial(page_of, _in(CHINESE)),
        "Chinese words, as small as it gets": partial(page_of, _in(CHINESE), size=SettingsPage.LEAST),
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
    page.how.answers[2].click()
    page.how.answers[2].notice()


def _wait(page: FocusPage) -> None:
    page._first.begin()
    page._first.notice()


def _in_vain(page: FocusPage) -> None:
    page.how.answers[2].click()
    for waiting in page.findChildren(Waiting):
        waiting.give_up()


def _by_twelve() -> FocusView:
    view = view_of("with one thing")
    assert view.usual is not None
    hours = ("8 am", "10 am", "noon", "2 pm", "4 pm", "6 pm")
    ticks = tuple(Tick(at=tick.at, label=label) for tick, label in zip(view.usual.ticks, hours, strict=True))
    return view.model_copy(update={"usual": view.usual.model_copy(update={"ticks": ticks})})


def _in(words: str) -> FocusView:
    """Every sentence as long as it could be, or in another script."""

    return view_of(
        "with one thing", title=f"{words}。" if words == CHINESE else f"{words}.", text=words, silent=words,
        connect=words, how=HowRow(text=words, said=Word(word="hard", label=words)),
    )
