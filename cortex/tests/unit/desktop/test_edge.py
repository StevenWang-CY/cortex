"""The line between a page and what stays below it."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, theme
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.tests.support.desktop import picture, place, pump


class Desk:
    """A page of some height, and something below it that stays."""

    def __init__(self, high: int, *, empty: int = 0) -> None:
        self.window = AppWindow("Test", (300, 200), (1, 1))
        self.page, self.inside, self.below = Page(bottom=empty), QWidget(), QWidget()
        self.inside.setFixedHeight(high)
        self.below.setFixedHeight(40)
        self.page.column.put(self.inside)
        self.edge = Edge(self.page)
        whole = Column(self.window)
        whole.put(self.page, takes_the_rest=True)
        whole.put(self.edge)
        whole.put(self.below)
        self.window.show()
        pump()

    @property
    def is_drawn(self) -> bool:
        """From side to side, in one colour, and different from what is above and below it."""

        image, box = picture(self.window), place(self.edge, self.window)
        assert box.height() == 1 and box.width() == image.width()
        colours = {image.pixelColor(x, box.top()).name() for x in range(image.width())}
        [colour] = colours
        assert colour in (DAY.rule.name(), NIGHT.rule.name(), DAY.paper.name(), NIGHT.paper.name())
        return colour in (DAY.rule.name(), NIGHT.rule.name())


def test_it_is_there_as_long_as_the_page_goes_on_behind_it() -> None:
    desk = Desk(high=1_000)
    bar = desk.page.verticalScrollBar()
    assert bar.maximum() > 0 and desk.is_drawn
    bar.setValue(bar.maximum() - 1)
    assert desk.is_drawn
    bar.setValue(bar.maximum())
    assert not desk.is_drawn
    bar.setValue(0)
    assert desk.is_drawn


def test_a_page_that_can_be_seen_whole_has_none() -> None:
    assert not Desk(high=60).is_drawn


def test_what_is_empty_below_the_last_words_is_nothing_that_goes_on() -> None:
    desk = Desk(high=1_000, empty=30)
    bar = desk.page.verticalScrollBar()
    bar.setValue(bar.maximum() - 31)
    assert desk.is_drawn
    bar.setValue(bar.maximum() - 30)
    assert not desk.is_drawn
    # Here is room for all but a part of what is empty.
    assert not Desk(high=150, empty=30).is_drawn and Desk(high=170, empty=30).is_drawn


def test_it_comes_and_goes_with_what_is_in_the_page_and_moves_nothing() -> None:
    desk = Desk(high=60)
    at = place(desk.below, desk.window)
    desk.inside.setFixedHeight(1_000)
    assert desk.is_drawn and place(desk.below, desk.window) == at
    desk.inside.setFixedHeight(60)
    assert not desk.is_drawn and place(desk.below, desk.window) == at


def test_by_night_it_is_a_line_of_the_night() -> None:
    desk = Desk(high=1_000)
    theme().show("night")
    pump()
    assert desk.is_drawn
    image, box = picture(desk.window), place(desk.edge, desk.window)
    assert image.pixelColor(10, box.top()) == NIGHT.rule
