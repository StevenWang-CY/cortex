"""The parts know nothing of the product, and every kind of decision has one place."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.apps import desktop_shell
from cortex.tests.support.overrides import overrides

SHELL = Path(desktop_shell.__file__).parent
HERE = "cortex.apps.desktop_shell"

THEME = {f"{HERE}.theme", f"{HERE}.mac_native", f"{HERE}.qt_calls"}
"""``mac_native`` says whether this person wants less motion."""
UI = THEME | {
    f"{HERE}.ui", f"{HERE}.font_assets",
    # The one drawing that desktop, browser and editor share.
    "cortex.libs.design.timetable", "cortex.libs.schemas.views",
}
FILES = [*sorted((SHELL / "theme").glob("*.py")), *sorted((SHELL / "ui").glob("*.py"))]


def tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def imported(path: Path) -> Iterator[str]:
    """Everything a file takes from elsewhere, by its full name."""

    for node in ast.walk(tree(path)):
        if isinstance(node, ast.ImportFrom):
            yield from (f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)


@pytest.mark.parametrize("path", FILES, ids=lambda path: f"{path.parent.name}/{path.stem}")
def test_a_part_stands_on_the_theme_and_on_nothing_above_it(path: Path) -> None:
    allowed = tuple(f"{module}." for module in (THEME if path.parent.name == "theme" else UI))
    for name in imported(path):
        assert not name.endswith(".QSettings"), "what a person chose is for the program to remember"
        if name.startswith("cortex."):
            assert f"{name}.".startswith(allowed), f"{path.name} takes {name}"


VIEWS = [SHELL / "window.py", *sorted((SHELL / "views").rglob("*.py"))]
THE_DAEMON = ("runtime_daemon", "reception", "parts", "api_gateway", "suggesting", "intervention_engine")


@pytest.mark.parametrize("path", VIEWS, ids=lambda path: str(path.relative_to(SHELL).with_suffix("")))
def test_a_view_knows_neither_the_program_nor_the_daemon(path: Path) -> None:
    """It draws documents and says what was pressed. Who brings them is not its business."""

    not_theirs = (f"{HERE}.app.", "cortex.storage.", *(f"cortex.services.{part}." for part in THE_DAEMON))
    assert [name for name in imported(path) if f"{name}.".startswith(not_theirs)] == []


def test_one_module_of_the_program_talks_to_the_daemon() -> None:
    talking = {
        path.stem
        for path in (SHELL / "app").glob("*.py")
        for name in imported(path)
        if f"{name}.".startswith(tuple(f"cortex.services.{part}." for part in THE_DAEMON))
    }
    assert talking == {"engine"}


def test_the_documents_are_loaded_before_qt() -> None:
    """PySide looks into every module that is loaded after it. With pydantic half there by then, and
    that depends on who comes first, the look ended in an ImportError."""

    first = "import sys, cortex.apps.desktop_shell.app.presenter; print(*sys.modules)"
    ran = subprocess.run([sys.executable, "-c", first], capture_output=True, text=True, timeout=60)
    order = ran.stdout.split()
    assert order, ran.stderr[-2000:]
    assert order.index("cortex.libs.schemas.views") < order.index("PySide6")


def test_one_place_writes_style_sheets_and_one_part_wears_them() -> None:
    wearing = {
        path.name
        for path in FILES
        for node in ast.walk(tree(path))
        if isinstance(node, ast.Attribute) and node.attr == "setStyleSheet"
    }
    assert wearing == {"window.py"}
    rules = {path.name for path in FILES if re.search(r"^Q\w+.*\{\{?$", path.read_text(), re.MULTILINE)}
    assert rules == {"sheet.py"}


def test_every_colour_comes_from_the_design() -> None:
    """A colour written down beside a part would stay the same at night."""

    for path in FILES:
        if path.name == "tokens.py":
            continue
        for node in ast.walk(tree(path)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not re.fullmatch(r"#[0-9A-Fa-f]{3,8}", node.value), f"{path.name}: {node.value}"
            named = isinstance(node, ast.Call) and ast.unparse(node.func).endswith("QColor")
            if named and node.args:
                assert not all(isinstance(arg, ast.Constant) for arg in node.args), (
                    f"{path.name}: {ast.unparse(node)}"
                )


def test_no_error_of_ours_goes_into_qt() -> None:
    """There it could end the program. See ``qt_calls.py``."""

    found = {f"{owner.__qualname__}.{name}": does for owner, name, does in overrides()}
    assert len(found) > 100, "they are found at all"
    bare = [name for name, does in found.items() if not getattr(does, "is_called_by_qt", False)]
    assert bare == [], "@called_by_qt is missing"
