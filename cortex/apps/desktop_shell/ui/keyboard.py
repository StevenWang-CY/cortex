"""Tab goes the way a person reads, whenever the parts were made."""

from __future__ import annotations

from collections.abc import Iterator

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractScrollArea, QLayout, QScrollArea, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.page import bring_into_view


def move_on(window: QWidget, *, forward: bool) -> bool:
    """Give the keyboard to the next stop in ``window``. Says whether there is one.

    Qt also asks for this when a part that has the keyboard goes away. The next one
    takes over then, with a ring only if the last one had one.
    """

    order, here = list(reading_order(window)), window.focusWidget()
    if not forward:
        order.reverse()
    gone = with_ring = False
    if here in order:
        at = order.index(here)
        order = order[at + 1 :] + order[:at]
        gone = not (here.isVisible() and here.isEnabled())
        with_ring = ring_of(here).around is here
    stop = next((part for part in order if _is_a_stop(part, window)), None)
    if stop is None:
        return False
    by_key = Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason
    stop.setFocus(Qt.FocusReason.OtherFocusReason if gone and not with_ring else by_key)
    bring_into_view(stop)
    return True


def _is_a_stop(part: QWidget, window: QWidget) -> bool:
    wants = bool(part.focusPolicy() & Qt.FocusPolicy.TabFocus) and part.focusProxy() is None
    return wants and part.isEnabled() and part.isVisibleTo(window)


def reading_order(root: QWidget) -> Iterator[QWidget]:
    """All parts in ``root``, in the order in which a person reads them.

    That is the order of the layouts. What stands in no layout comes last, from the
    top down and from left to right. Of a scroll area only the content counts: Python
    would lose its bars and all that is reached through the containers around them.
    """

    held: list[QWidget] = []
    loose: list[QWidget] = []
    if isinstance(root, QAbstractScrollArea):
        content = root.widget() if isinstance(root, QScrollArea) else None
        if content is not None:
            held.append(content)
    else:
        if (layout := root.layout()) is not None:
            held.extend(_held_by(layout))
        loose.extend(
            child for child in root.children()
            if isinstance(child, QWidget) and not child.isWindow() and child not in held
        )
    for part in [*held, *sorted(loose, key=lambda child: (child.y(), child.x()))]:
        yield part
        yield from reading_order(part)


def _held_by(layout: QLayout) -> Iterator[QWidget]:
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item is None:
            continue
        part, inner = item.widget(), item.layout()
        if part is not None:
            yield part
        elif inner is not None:
            yield from _held_by(inner)
