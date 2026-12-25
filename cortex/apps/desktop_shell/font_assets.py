"""The app brings its own voice and does not start without it.

A missing font would not stop Qt. It would take another one, and every line
would be a little too long.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Final

from cortex.apps.desktop_shell.theme.tokens import VOICE

logger = logging.getLogger(__name__)

FONT_FILE: Final = "YsabeauOffice[wght].ttf"

_installed = False


def asset_root() -> Path:
    """``cortex/assets``: in the source tree, or inside the packaged app."""

    if getattr(sys, "frozen", False):
        resources = getattr(sys, "_MEIPASS", None)
        if not isinstance(resources, str) or not resources:
            raise RuntimeError("frozen Cortex process has no resource root")
        return Path(resources) / "cortex" / "assets"
    return Path(__file__).resolve().parents[2] / "assets"


def font_asset_root() -> Path:
    return asset_root() / "fonts"


def install_application_fonts() -> None:
    """Register the font with Qt. Call it once there is an application, before any window."""

    global _installed
    if _installed:
        return

    from PySide6.QtGui import QFontDatabase

    path = font_asset_root() / FONT_FILE
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"required display font is missing or empty: {path}")
    number = QFontDatabase.addApplicationFont(str(path))
    if number < 0:
        raise RuntimeError(f"Qt rejected bundled display font: {path}")
    families = set(QFontDatabase.applicationFontFamilies(number))
    if VOICE not in families:
        raise RuntimeError(f"{path.name} holds {sorted(families)}, not {VOICE!r}")
    _installed = True
    logger.info("startup.fonts_ready family=%s", VOICE)


__all__ = ["FONT_FILE", "asset_root", "font_asset_root", "install_application_fonts"]
