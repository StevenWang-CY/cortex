"""One command knows everything that a program wrote."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from cortex.scripts.generated import MADE, chosen

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
OTHERWISE = {
    "generate_release_evidence",  # written for one release, not kept
    "sync_design_tokens",  # the tokens of the surfaces that are being replaced
}


def test_no_generator_is_left_out() -> None:
    written = {path.stem for prefix in ("generate", "sync") for path in SCRIPTS.glob(f"{prefix}_*.py")}
    assert written - OTHERWISE == {made.module for made in MADE} - {"pictures"}


@pytest.mark.parametrize("made", MADE, ids=lambda made: made.name)
def test_each_can_be_checked(made: object) -> None:
    module = importlib.import_module(f"cortex.scripts.{made.module}")
    source = Path(module.__file__ or "")
    source = source.with_name("__main__.py") if source.name == "__init__.py" else source
    assert '"--check"' in source.read_text()


@pytest.mark.parametrize(
    ("file", "follows"),
    [
        ("cortex/link/relay.py", {"relay", "pictures"}),
        ("cortex/libs/schemas/views.py", {"types", "views", "participant"}),
        ("cortex/libs/design/design.yaml", {"design"}),
        ("README.md", set()),
    ],
)
def test_what_follows_from_a_file(file: str, follows: set[str]) -> None:
    assert {made.name for made in chosen([file])} == follows
