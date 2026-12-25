"""The small window that asks how the last half hour was."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.question import QuestionSheet
from cortex.libs.schemas.views import QuestionView
from cortex.scripts.desktop_scenes import CHINESE, Scene, documents


def scenes() -> Iterator[Scene]:
    for name in ("the first one", "a later one"):
        yield Scene(f"question, {name}", partial(sheet, view_of(name)), view=True)
    words = view_of("the first one").model_copy(update={"title": f"{CHINESE}？", "text": f"{CHINESE}。"})
    yield Scene("question, in Chinese", partial(sheet, words), view=True)


def view_of(name: str) -> QuestionView:
    return QuestionView.model_validate(documents("question")[name])


def sheet(view: QuestionView) -> QWidget:
    """Time stands still in a picture."""

    window = QuestionSheet(clock=lambda: view.end)
    window.apply(view)
    window._over.stop()
    window._presence.jump(1.0)
    return window
