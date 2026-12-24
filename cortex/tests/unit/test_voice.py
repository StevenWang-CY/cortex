"""The letters that browser and editor load for a goal in another language."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from cortex.scripts import cut_voice


def test_they_are_cut_from_the_font_of_the_desktop_app() -> None:
    assert cut_voice.main(["--check"]) == 0, "run `python -m cortex.scripts.cut_voice`"


def test_a_file_that_is_no_longer_what_it_should_be_is_noticed_and_written_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "fonts").mkdir()
    for path in (cut_voice.KIT / "fonts").glob("*.woff"):
        shutil.copy(path, tmp_path / "fonts")
    monkeypatch.setattr(cut_voice, "KIT", tmp_path)
    monkeypatch.setattr(cut_voice, "ROOT", tmp_path)
    greek, latin = tmp_path / "fonts" / "voice-greek.woff", tmp_path / "fonts" / "voice-latin.woff"
    right = greek.read_bytes()
    shutil.copy(latin, greek)
    assert cut_voice.main(["--check"]) == 1
    greek.unlink()
    assert cut_voice.main(["--check"]) == 1
    assert cut_voice.main([]) == 0
    assert cut_voice.tables(greek.read_bytes()) == cut_voice.tables(right)


@pytest.mark.parametrize(("name", "letters"), list(cut_voice.wanted(cut_voice.SHEET.read_text())))
def test_every_letter_of_its_kind_is_in_it_and_the_browser_knows(
    name: str, letters: set[int]
) -> None:
    whole = set(TTFont(cut_voice.FONT).getBestCmap())
    assert set(TTFont(cut_voice.KIT / name).getBestCmap()) == whole & letters
    assert whole & letters


def test_the_browser_looks_for_no_letter_in_two_files() -> None:
    files = [letters for _, letters in cut_voice.wanted(cut_voice.SHEET.read_text())]
    assert len(set().union(*files)) == sum(map(len, files))
