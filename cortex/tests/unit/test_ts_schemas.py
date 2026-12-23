"""The types that the browser and the editor compile against."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel

from cortex.scripts import generate_ts_schemas as made


def test_what_a_model_does_not_name_is_not_there() -> None:
    definitions = made.schema()["$defs"]

    assert definitions["DayView"]["additionalProperties"] is False
    assert "title" not in definitions["DayView"]["properties"]["day"]


def test_a_pair_is_a_pair() -> None:
    lines = made.schema()["$defs"]["EditorContext"]["properties"]["visible_range"]

    assert lines["items"] == [{"type": "integer"}, {"type": "integer"}]
    assert lines["additionalItems"] is False


def test_two_models_of_one_name_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("one", "other"):
        module = ModuleType(f"cortex.libs.schemas.{name}")
        module.Twice = type("Twice", (BaseModel,), {"__module__": module.__name__})  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(made, "WIRE", ("one", "other"))

    with pytest.raises(ValueError, match="Twice"):
        made.models()


def test_a_check_writes_nothing_and_says_what_is_old(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(made, "ROOT", tmp_path)
    monkeypatch.setattr(made, "OUTPUT", tmp_path / "types.d.ts")
    monkeypatch.setattr(made, "generate", lambda: "export type New = 1;\n")

    assert made.main(["--check"]) == 1
    assert "+export type New" in capsys.readouterr().out
    assert not made.OUTPUT.exists()
    assert made.main([]) == 0
    assert made.main(["--check"]) == 0


def test_without_the_translator_it_says_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(made, "JSON2TS", tmp_path / "json2ts")

    with pytest.raises(SystemExit, match="make setup"):
        made.generate()
