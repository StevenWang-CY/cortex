"""The command that lets anybody watch a mistake being found."""

from __future__ import annotations

import pytest

from cortex.tests.simulation.mistakes import FOUND_BY_A_SCENE, FOUND_BY_LUCK
from cortex.tests.simulation.tell import main


@pytest.mark.parametrize("mistake", ["the relay says yes to two at once", *FOUND_BY_A_SCENE])
def test_a_mistake_is_told_as_a_story(mistake: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(mistake.split()) == 0
    told = capsys.readouterr().out
    assert f"The mistake: {mistake}." in told and "every promise held" not in told
    assert "mac1" in told and "went as it should" not in told


def test_without_a_name_it_lists_them(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    listed = capsys.readouterr().out
    assert all(name in listed for name in [*FOUND_BY_LUCK, *FOUND_BY_A_SCENE])
    assert main(["no such thing"]) == 2


def test_an_ordinary_run_holds(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--seed", "7", "--macs", "3"]) == 0
    assert "1 stories told, and every promise held" in capsys.readouterr().out
