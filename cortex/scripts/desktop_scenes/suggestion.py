"""The suggestion card, in every state of ``contracts/views.json`` and in those it has of its own."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial

from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.libs.schemas.views import Choice, StepView, SuggestionView
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene, documents

NOW = 1_797_949_680_000
"""When the documents of the contract were written."""
A_MOMENT = 1_000
"""After so many milliseconds a button that has just come can be pressed."""


class _Clock:
    """Stands still, so that no card runs out while somebody looks at its picture."""

    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> int:
        return self.now


def scenes() -> Iterator[Scene]:
    for name, document in documents("suggestion").items():
        view = SuggestionView.model_validate(document)
        yield Scene(f"suggestion, {name}", partial(_card, view), view=True)
    proposed = SuggestionView.model_validate(documents("suggestion")["proposed"])
    done = SuggestionView.model_validate(documents("suggestion")["done"])
    yield Scene("suggestion, why", partial(_card, proposed, press="why"), view=True)
    yield Scene("suggestion, agreed to", partial(_card, proposed, press="do"), view=True)
    yield Scene("suggestion, nobody answers", partial(_card, proposed, press="do", answered=False), view=True)
    yield Scene("suggestion, no answer to undo", partial(_card, done, press="undo", answered=False), view=True)
    yield Scene("suggestion, time over", partial(_card, done, over=True), view=True)
    yield Scene("suggestion, too late to agree", partial(_card, proposed, over=True), view=True)
    yield Scene("suggestion, a break", partial(_card, BREAK), view=True)
    yield Scene("suggestion, only shown", partial(_card, proposed.model_copy(update=ONLY_SHOWN)), view=True)
    yield Scene("suggestion, in Chinese", partial(_card, HAN), view=True)
    yield Scene("suggestion, without end", partial(_card, ENDLESS, press="why"), view=True)


def _card(
    view: SuggestionView, *, press: str = "", answered: bool = True, over: bool = False
) -> QWidget:
    clock = _Clock()
    card = SuggestionCard(now=clock)
    card.apply(view)
    clock.now += A_MOMENT
    buttons = {"why": card.choices.why, "do": card.choices.main, "undo": card.choices.marked}
    if press:
        buttons[press].click()
    if not answered:
        card._answer.give_up()
    if over and view.ends is not None:
        # Somebody's pointer is on it. The one of a gallery is nowhere.
        QApplication.processEvents()
        card.choices.tell(card._standing.line(view.ends), facts=False)
        card.fit()
    # It has arrived. Nobody waits for that in front of a picture.
    card._presence.jump(1.0)
    return card


BREAK = SuggestionView(
    rev=1, id="break", phase="proposed", title="Fifty minutes of work.",
    text="You wanted to be told about a break.",
    main=Choice(act="do", label="Breathe for five"), note="",
    asides=(Choice(act="not_now", label="Not now"),),
)
ONLY_SHOWN = {
    "main": None, "note": "Cortex only shows this. Doing it is switched off in the settings.",
}
HAN = SuggestionView(
    rev=1, id="han", phase="proposed", title=f"“{CHINESE}”已经放了四十分钟，刚才一直在看视频",
    text="目标还在原来的地方。最后改动的是 chapter-2.tex，第 118 行。",
    steps=(
        StepView(id="a", text=f"回到《{CHINESE}》的草稿，从上次停下的那一段继续", where="VS Code", state="proposed"),
        StepView(id="b", text="打开论文第八页", where="lamport.azurewebsites.net", state="proposed"),
    ),
    main=Choice(act="do", label="两个都做"),
    asides=(Choice(act="not_now", label="现在不要"), Choice(act="why", label="为什么？")),
)
ENDLESS = SuggestionView(
    rev=1, id="endless", phase="proposed", title=LONG, text=f"{LONG}. {LONG}.",
    steps=tuple(
        StepView(id=str(number), text=LONG, where="documentation.of-every-library.example.org", state="proposed")
        for number in range(9)
    ),
    main=Choice(act="do", label="Do all nine"),
    asides=(Choice(act="not_now", label="Not now"), Choice(act="why", label="Why this?")),
    why=(LONG,) * 12,
)
