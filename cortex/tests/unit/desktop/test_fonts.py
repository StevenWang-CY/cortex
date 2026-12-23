"""The app brings its own font, exactly the one it says, and does not start without it."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from PySide6.QtGui import QFontDatabase, QFontMetricsF

from cortex.apps.desktop_shell import font_assets
from cortex.apps.desktop_shell.theme.tokens import VOICE
from cortex.apps.desktop_shell.theme.typeface import Face

FONTS = font_assets.font_asset_root()


def test_the_fonts_are_the_ones_the_readme_names() -> None:
    named = dict(re.findall(r"\| `([^`]+)` \| `([0-9a-f]{64})` \|", (FONTS / "README.md").read_text()))
    assert set(named) == {path.name for path in FONTS.iterdir()} - {"README.md"}
    for name, digest in named.items():
        assert hashlib.sha256((FONTS / name).read_bytes()).hexdigest() == digest, name


def test_the_licence_travels_with_the_font() -> None:
    licence = (FONTS / "OFL.txt").read_text(encoding="utf-8")
    assert "The Ysabeau Project Authors" in licence and "SIL OPEN FONT LICENSE Version 1.1" in licence


def test_qt_knows_the_voice_at_every_weight() -> None:
    """Left to itself, Qt would take the nearest of the nine weights that have a name."""

    assert VOICE in QFontDatabase.families()
    widths = [
        QFontMetricsF(Face("voice", 100, 120, weight).font).horizontalAdvance("Hamburg")
        for weight in (300, 460, 500, 560, 620, 700)
    ]
    assert widths == sorted(widths) and len(set(widths)) == len(widths)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [(None, "missing or empty"), (b"", "missing or empty"), (b"no font at all", "Qt rejected")],
)
def test_without_its_font_the_app_does_not_start(
    content: bytes | None, complaint: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if content is not None:
        (tmp_path / font_assets.FONT_FILE).write_bytes(content)
    monkeypatch.setattr(font_assets, "_installed", False)
    monkeypatch.setattr(font_assets, "font_asset_root", lambda: tmp_path)
    with pytest.raises(RuntimeError, match=complaint):
        font_assets.install_application_fonts()


def test_a_file_with_another_face_in_it_is_not_the_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(font_assets, "_installed", False)
    monkeypatch.setattr(font_assets, "VOICE", "Somebody Else")
    with pytest.raises(RuntimeError, match="not 'Somebody Else'"):
        font_assets.install_application_fonts()


def test_a_packaged_app_finds_its_assets_where_they_were_unpacked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.frozen", True, raising=False)
    with pytest.raises(RuntimeError, match="no resource root"):
        font_assets.asset_root()
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    assert font_assets.asset_root() == tmp_path / "cortex" / "assets"
