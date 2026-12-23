"""Draw every part and every window of the desktop app in every state, by day and by night.

Usage::

    python -m cortex.scripts.desktop_gallery OUT                 # all pictures, and a page with them
    python -m cortex.scripts.desktop_gallery OUT --only stops    # those whose name contains "stops"

What there is to draw is in ``cortex/scripts/desktop_scenes``. Tests take the same
scenes and ask each of them whether anything is clipped, unnamed or hard to read.
Nothing here needs a screen, a daemon, a camera or a setting.
"""

from __future__ import annotations

import argparse
import html
import importlib
import json
import os
import pkgutil
import sys
import tempfile
from collections.abc import Iterator, Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.font_assets import install_application_fonts
from cortex.apps.desktop_shell.theme.palette import Kind, theme
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.scripts import desktop_scenes
from cortex.scripts.desktop_scenes import Scene

KINDS: tuple[Kind, ...] = ("day", "night")


def scenes() -> Iterator[Scene]:
    """Those of every module in ``desktop_scenes``."""

    names = sorted(found.name for found in pkgutil.iter_modules(desktop_scenes.__path__))
    for name in names:
        yield from importlib.import_module(f"{desktop_scenes.__name__}.{name}").scenes()


def draw(out: Path, only: str = "") -> list[tuple[str, dict[Kind, Path]]]:
    """Write the pictures. Needs an application that was started by :func:`main`."""

    out.mkdir(parents=True, exist_ok=True)
    drawn = []
    for scene in scenes():
        if only and only not in scene.name:
            continue
        files: dict[Kind, Path] = {}
        for kind in KINDS:
            theme().show(kind)
            window = scene.build()
            window.show()
            QApplication.processEvents()
            files[kind] = out / f"{scene.name.replace(' ', '-').replace(',', '')}-{kind}.png"
            window.grab().save(str(files[kind]))
            window.close()
            window.deleteLater()
        drawn.append((scene.name, files))
    theme().show(None)
    return drawn


def _index(drawn: Sequence[tuple[str, dict[Kind, Path]]]) -> str:
    rows = "\n".join(
        f"<h2>{html.escape(name)}</h2><p>"
        + "".join(f'<img src="{path.name}" alt="{kind}">' for kind, path in files.items())
        + "</p>"
        for name, files in drawn
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Desktop gallery</title>'
        "<style>body{font:13px system-ui;margin:32px;background:#9aa5a0;color:#132921}"
        "p{display:flex;gap:24px;align-items:flex-start}img{zoom:.5}</style>\n" + rows + "</html>\n"
    )


def _application(scale: int) -> QApplication:
    """Qt without a screen, with the Mac's 72 dots to the inch. It reads that once, as it starts."""

    screen = {"name": "Mac", "x": 0, "y": 0, "width": 1440 * scale, "height": 900 * scale,
              "logicalDpi": 72, "logicalBaseDpi": 72, "dpr": 1}
    with tempfile.TemporaryDirectory(prefix="cortex-gallery-") as folder:
        kept = Path(folder) / "screen.json"
        kept.write_text(json.dumps({"screens": [screen]}), encoding="utf-8")
        os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={kept}"
        os.environ["QT_SCALE_FACTOR"] = str(scale)
        running = QApplication(["cortex-gallery"])
    install_application_fonts()
    running.setFont(face("body").font)
    return running


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("out", type=Path, help="where the pictures go")
    parser.add_argument("--only", default="", help="only scenes whose name contains this")
    parser.add_argument("--scale", type=int, default=2, help="pixels for each point (default 2)")
    chosen = parser.parse_args(arguments)
    running = _application(chosen.scale)
    drawn = draw(chosen.out, chosen.only)
    (chosen.out / "index.html").write_text(_index(drawn), encoding="utf-8")
    print(f"{len(drawn)} scenes in {chosen.out}")
    running.quit()
    return 0 if drawn else 1


if __name__ == "__main__":
    sys.exit(main())
