"""Nothing can reach Claude but through what the person has read, or has said "Go ahead" to."""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
FOLDERS = ("application", "apps", "libs", "link", "scripts", "services", "storage")
ENGINE = "cortex/services/llm_engine"
PICTURES = {"cortex/scripts/desktop_scenes/claude.py"}
"""It draws a window in which somebody has said "Go ahead". Nothing is asked there."""


@cache
def program() -> tuple[tuple[str, ast.AST], ...]:
    """Every part of the program, with the name of its file."""

    files = [file for folder in FOLDERS for file in (ROOT / "cortex" / folder).rglob("*.py")]
    assert len(files) > 200, "this has to look at the whole program"
    return tuple(
        (file.relative_to(ROOT).as_posix(), node)
        for file in files
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call | ast.Import | ast.ImportFrom)
    )


@pytest.mark.parametrize(
    ("name", "where"),
    [
        # Whoever makes the words, whoever makes a request of them, and whoever builds that one.
        ("Outbound", f"{ENGINE}/cleaning.py"),
        ("request_for", f"{ENGINE}/anthropic_planner.py"),
        ("write_plan", "cortex/services/claude.py"),
        # What nobody has read goes for a card, before it is shown.
        ("send_unread", "cortex/services/suggesting/writer.py"),
        # "Go ahead" is said to an example that stands there, by somebody at a window.
        ("given", "cortex/services/asking.py"),
        ("agree", "cortex/services/reception.py"),
        ("go_ahead", "cortex/services/reception.py"),
    ],
)
def test_there_is_one_place_for_each_part_of_the_way(name: str, where: str) -> None:
    assert calling(name) - PICTURES == {where}


def calling(name: str) -> set[str]:
    """The files in which something of this name is called."""

    return {
        file
        for file, node in program()
        if isinstance(node, ast.Call)
        and name in (getattr(node.func, "id", None), getattr(node.func, "attr", None))
    }


def test_what_somebody_has_read_goes_from_where_it_stood_before_them() -> None:
    sending = {
        file
        for file, node in program()
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", None) == "send"
        and getattr(getattr(node.func, "value", None), "attr", None) in ("claude", "_claude")
    }
    assert sending == {"cortex/services/asking.py"}


def test_nobody_else_makes_such_a_permission() -> None:
    """It could cover something that nobody has read. Where it is kept it is only read again."""

    making = {
        file
        for file, node in program()
        if isinstance(node, ast.ImportFrom)
        and node.module == "cortex.libs.schemas.privacy"
        and any(alias.name == "Standing" for alias in node.names)
    } & calling("Standing")
    assert making == {f"{ENGINE}/standing.py"}


def test_only_one_module_speaks_to_whoever_sends() -> None:
    """Others may know how an answer looks."""

    speaking = {
        file
        for file, node in program()
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if (node.module == "cortex.libs.llm" and alias.name in ("wire", "*"))
        or (
            node.module == "cortex.libs.llm.wire"
            and alias.name not in ("Departure", "Heard", "Trouble")
        )
    } | {
        file
        for file, node in program()
        if isinstance(node, ast.Import)
        and any(alias.name == "cortex.libs.llm.wire" for alias in node.names)
    }
    assert speaking == {f"{ENGINE}/anthropic_planner.py"}


def test_only_one_module_knows_the_library_that_sends() -> None:
    importing = {
        file
        for file, node in program()
        for name in (
            [node.module or ""] if isinstance(node, ast.ImportFrom)
            else [alias.name for alias in node.names] if isinstance(node, ast.Import)
            else []
        )
        if name.split(".")[0] == "anthropic"
    }  # fmt: skip
    assert importing == {"cortex/libs/llm/wire.py"}
