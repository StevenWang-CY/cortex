"""Nothing can reach Claude but through what the person has read."""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
FOLDERS = ("application", "apps", "libs", "link", "scripts", "services", "storage")
ENGINE = "cortex/services/llm_engine"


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
        ("AnthropicPlanner", f"{ENGINE}/__init__.py"),
    ],
)
def test_there_is_one_place_for_each_part_of_the_way(name: str, where: str) -> None:
    calling = {
        file
        for file, node in program()
        if isinstance(node, ast.Call)
        and name in (getattr(node.func, "id", None), getattr(node.func, "attr", None))
    }
    assert calling == {where}


def test_only_one_module_speaks_to_whoever_sends() -> None:
    """Others may know how an answer looks, or what came of a question about a key."""

    speaking = {
        file
        for file, node in program()
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if (node.module == "cortex.libs.llm" and alias.name in ("wire", "*"))
        or (
            node.module == "cortex.libs.llm.wire"
            and alias.name not in ("Departure", "Heard", "KeyAnswer", "Trouble")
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
