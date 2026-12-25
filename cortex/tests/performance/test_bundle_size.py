"""How much of the browser extension there is.

A new tab has to be there when the key is let go, so whatever runs in a page has
a limit, and so has everything that is shipped. The limits lie a little above what
is there, so whoever adds something larger notices it here and says why. Sizes are
measured in the production build and nowhere else: nothing but that reaches a
person. Without a build there is nothing to measure. CI builds the extension right
before.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "apps" / "browser_extension" / "build"
CHROME = BUILD / "chrome-mv3-prod"
EDGE = BUILD / "edge-mv3-prod"

PAGES = {"newtab": 46_000, "popup": 47_500, "setup": 47_500, "away": 45_500}
"""What a page may run, in bytes of script: its own and what it shares with the others."""

FILES = {
    ("background.js",): 76_500,
    ("reading.js", "leetcode.js"): 10_000,
    ("assets/voice.woff2",): 25_000,
    # Loaded only if one of its letters is on the page.
    ("assets/voice-latin.woff",): 18_000,
    ("assets/voice-greek.woff",): 18_000,
    ("assets/voice-cyrillic.woff",): 18_000,
}
WHOLE = 245_000

pytestmark = pytest.mark.skipif(
    not (CHROME / "background.js").is_file(),
    reason="the extension is not built; run `make ext`",
)


def files(folder: Path) -> Iterator[Path]:
    return (path.relative_to(folder) for path in folder.rglob("*") if path.is_file())


def size(*names: str | Path) -> int:
    return sum((CHROME / name).stat().st_size for name in names)


@pytest.mark.parametrize(("page", "most"), PAGES.items())
def test_a_page_runs_no_more_than_its_share(page: str, most: int) -> None:
    others = {f"{other}.js" for other in PAGES if other != page}
    scripts = [
        path
        for path in files(CHROME)
        if path.parent.name == "assets" and path.suffix == ".js" and path.name not in others
    ]
    assert Path("assets", f"{page}.js") in scripts
    assert size(*scripts) <= most


@pytest.mark.parametrize(("names", "most"), FILES.items())
def test_a_file_has_its_limit(names: tuple[str, ...], most: int) -> None:
    assert size(*names) <= most


def test_the_whole_package_stays_small() -> None:
    assert size(*files(CHROME)) < WHOLE


def test_whatever_was_built_in_brings_its_licence() -> None:
    notices, font = (
        (CHROME / "assets" / name).read_text(encoding="utf-8") for name in ("NOTICES.txt", "OFL.txt")
    )
    assert notices.startswith("preact ") and "Permission is hereby granted" in notices
    assert "SIL OPEN FONT LICENSE" in font


def test_every_file_a_page_or_the_manifest_names_is_there() -> None:
    """A limit is easy to keep by leaving something out."""

    present = {path.as_posix() for path in files(CHROME)}
    for page in PAGES:
        text = (CHROME / f"{page}.html").read_text(encoding="utf-8")
        named = {part.split('"')[0] for part in text.split('"./')[1:]}
        assert named and named <= present, page


def test_the_build_says_which_one_it_is() -> None:
    """By this the extension notices that the app has replaced it; see ``between/build.ts``."""

    beside = json.loads((CHROME / "build.json").read_text(encoding="utf-8"))
    others = {path.as_posix() for path in files(CHROME)} - {"build.json"}
    assert set(beside["files"]) == others
    marked = {name for name in others if beside["build"] in (CHROME / name).read_text("latin-1")}
    assert "background.js" in marked
    assert any(name.startswith("assets/") for name in marked)


def test_both_browsers_run_the_same_files() -> None:
    assert sorted(files(CHROME)) == sorted(files(EDGE))
    for path in files(CHROME):
        assert (CHROME / path).read_bytes() == (EDGE / path).read_bytes(), path
