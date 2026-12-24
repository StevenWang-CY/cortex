"""Everything of all days, asked for one after the other."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC
from pathlib import Path

import pytest
from PySide6.QtCore import QObject

from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.scripts.desktop_scenes import documents
from cortex.services.presentation.words import Calendar
from cortex.tests.support.desktop import application, until
from cortex.tests.unit.desktop.played_engine import PlayedEngine

NO_ANSWER = {"code": "no_answer", "detail": "it could not be carried out"}


class Desk:
    def __init__(self) -> None:
        application()
        self.engine, self.parent = PlayedEngine(), QObject()
        self.export = Export(
            Presenter(self.engine), Errands(self.parent),  # type: ignore[arg-type]
            lambda: Calendar(UTC), self.parent,
        )  # fmt: skip
        self.heard: list[tuple[str, str, bool]] = []
        self.export.done.connect(lambda *what: self.heard.append(what))

    @property
    def asked(self) -> list[str]:
        return [about for about, _ in self.engine.said]

    def answers(self, number: int, about: str, said: dict[str, object]) -> None:
        """The question that was asked as the ``number``-th."""

        self.engine.tells(about, said, self.engine.names[number][0])


@pytest.fixture
def desk() -> Iterator[Desk]:
    yield Desk()


def test_one_that_was_given_up_does_not_go_on(desk: Desk, tmp_path: Path) -> None:
    """Somebody has chosen another file. The questions for the first one would go through all days
    for nothing, and in the end write it."""

    days = documents("days")["some days"]
    desk.export.save(str(tmp_path / "first.csv"), "csv")
    desk.export.save(str(tmp_path / "second.csv"), "csv")
    desk.answers(0, "DAYS_VIEW", days)
    assert desk.asked == ["REQUEST_DAYS"] * 2
    desk.answers(1, "DAYS_VIEW", {**days, "days": days["days"][:1], "before": None})
    assert desk.asked[2:] == ["REQUEST_SESSIONS"]
    desk.answers(2, "SESSIONS", {"day": days["days"][0]["date"], "sessions": []})
    until(lambda: bool(desk.heard))
    assert desk.heard == [(str(tmp_path / "second.csv"), "", False)]
    assert not (tmp_path / "first.csv").exists()


def test_what_cortex_cannot_read_ends_it_at_once(desk: Desk, tmp_path: Path) -> None:
    desk.export.save(str(tmp_path / "days.csv"), "csv")
    desk.answers(0, "ERROR", NO_ANSWER)
    assert desk.heard == [(str(tmp_path / "days.csv"), "Cortex can’t read those days.", False)]
    assert not (tmp_path / "days.csv").exists()


def test_a_cortex_that_goes_meanwhile_ends_it_too(desk: Desk, tmp_path: Path) -> None:
    desk.export.save(str(tmp_path / "days.csv"), "csv")
    desk.engine.is_("stopped")
    assert desk.heard == [(str(tmp_path / "days.csv"), "Cortex didn’t answer.", False)]
