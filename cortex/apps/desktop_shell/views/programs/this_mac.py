"""What connecting a browser or an editor takes of macOS.

Every call here may last for seconds: a helper is started, a tool installs something, an
application comes up. None of them may be made where a window waits for it.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Protocol

from cortex import __version__
from cortex.apps.desktop_shell.views.programs.extension import Profiles, in_editor
from cortex.apps.desktop_shell.views.programs.known import KNOWN, Program
from cortex.apps.desktop_shell.views.programs.model import Found

logger = logging.getLogger(__name__)

APP: Final = Path("/Applications/Cortex.app")
"""Where Cortex has to be. macOS runs a copy from anywhere else at an address of its own
choosing, and a browser that was told that address would not find Cortex the next day."""
_SOURCE: Final = Path(__file__).resolve().parents[4]
_OPENS_WITHIN: Final = 8.0
_INSTALLS_WITHIN: Final = 60.0

MISPLACED: Final = (
    "Cortex has to be in the folder Applications before anything can connect to it. Move it there,"
    " open it from there, and connect them then."
)


class CannotConnect(Exception):
    """It did not work. The message says why, and what to do, in words for the person."""


@dataclass(frozen=True, slots=True)
class Installed:
    program: Program
    app: Path


class Mac(Protocol):
    """What the rest of this package asks for. A test has a Mac of its own."""

    @property
    def misplaced(self) -> bool:
        """This copy of Cortex runs from a place where nothing can find it tomorrow."""

    def installed(self) -> Sequence[Installed]:
        """The browsers and editors that are here, first the one this person browses with."""

    def look(self, one: Installed) -> Found:
        """How it stands. Of a browser this starts the helper that it would start."""

    def glance(self, one: Installed) -> Found:
        """Only whether the extension is there. It costs next to nothing, so it can be asked for
        again and again."""

    def connect(self, one: Installed) -> Path | None:
        """Do all that can be done without a person. Raises :class:`CannotConnect`.

        For a browser it returns the folder that its owner has to hand to it.
        """

    def open_page(self, one: Installed) -> bool:
        """Show the browser's page about extensions. Says whether that worked."""


def _opens_pages() -> Path | None:
    """The program in which macOS opens a page."""

    try:
        from AppKit import NSWorkspace
        from Foundation import NSURL
    except ImportError:
        return None
    page = NSURL.URLWithString_("https://example.org")
    app = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(page)
    return Path(str(app.path())) if app is not None else None


def _find(maker_calls_it: str) -> Path | None:
    """Where macOS has seen an application, in whichever folder that is."""

    try:
        from AppKit import NSWorkspace
    except ImportError:
        return None
    app = NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(maker_calls_it)
    return Path(str(app.path())) if app is not None else None


class ThisMac:
    """The real one."""

    def __init__(
        self, *, packaged: bool | None = None, home: Path | None = None,
        applications: Sequence[Path] | None = None, app: Path = APP, runs_from: str | None = None,
        opens_pages: Callable[[], Path | None] = _opens_pages,
        find: Callable[[str], Path | None] = _find,
    ) -> None:
        self._packaged = bool(getattr(sys, "frozen", False)) if packaged is None else packaged
        self._home = home or Path.home()
        self._applications = applications or (Path("/Applications"), self._home / "Applications")
        self._app = app
        self._runs_from = Path(runs_from or sys.executable).resolve()
        self._opens_pages = opens_pages
        self._find = find
        self._profiles: dict[str, Profiles] = {}

    @property
    def misplaced(self) -> bool:
        """An older Cortex may lie in the right place. It is not this one, and a browser would be
        given its extension and its helper."""

        return self._packaged and not self._runs_from.is_relative_to(self._app.resolve())

    def installed(self) -> list[Installed]:
        found = []
        for program in KNOWN:
            app = self._where_is(program)
            if app is not None:
                found.append(Installed(program, app))
        first = self._opens_pages()
        return sorted(found, key=lambda one: one.app != first)

    def _where_is(self, program: Program) -> Path | None:
        """In one of the two usual folders, or where else macOS knows it to be."""

        for folder in self._applications:
            if (usual := folder / program.bundle).is_dir():
                return usual
        elsewhere = self._find(program.maker_calls_it)
        if elsewhere is None or ".Trash" in elsewhere.parts or not elsewhere.is_dir():
            return None
        return elsewhere

    # -- looking ------------------------------------------------------------

    def look(self, one: Installed) -> Found:
        found = self.glance(one)
        if one.program.kind == "editor":
            return found
        from cortex.scripts.install_native_host import verify_browser_installation

        seen = verify_browser_installation(one.program.full_name)
        if not seen.ok:
            logger.info("%s does not reach Cortex: %s", one.program.name, seen.error)
        return replace(found, reaches=seen.ok)

    def glance(self, one: Installed) -> Found:
        if one.program.kind == "editor":
            return in_editor(self._home / one.program.keeps / "extensions")
        from cortex.scripts.install_native_host import BROWSER_PROFILES

        if one.program.id not in self._profiles:
            self._profiles[one.program.id] = Profiles(Path(BROWSER_PROFILES[one.program.full_name]))
        return self._profiles[one.program.id].look()

    # -- connecting ---------------------------------------------------------

    def connect(self, one: Installed) -> Path | None:
        if self.misplaced:
            raise CannotConnect(MISPLACED)
        if one.program.kind == "browser":
            return self._introduce(one.program)
        self._install_into(one)
        return None

    def _introduce(self, browser: Program) -> Path:
        """Tell a browser where Cortex is, and try it out."""

        from cortex.scripts.install_native_host import install

        try:
            # It tries out what it has written, as the browser would, before it says yes.
            install(
                project_root=str(self._app) if self._packaged else None,
                target_browsers=(browser.full_name,),
            )
        except (Exception, SystemExit) as error:
            logger.exception("%s could not be told where Cortex is", browser.name)
            raise CannotConnect(
                f"{browser.name} could not be told where Cortex is, so nothing is connected. Try"
                " once more. If it stays like this, download Cortex again."
            ) from error
        folder = self._part(
            f"browser_extension_{browser.id}", f"apps/browser_extension/build/{browser.id}-mv3-prod"
        )
        if not (folder / "manifest.json").is_file():
            raise _incomplete(folder)
        return folder

    def open_page(self, one: Installed) -> bool:
        try:
            _run(["/usr/bin/open", "-a", str(one.app), one.program.page], _OPENS_WITHIN)
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("%s did not show its extensions: %s", one.program.name, _said(error))
            return False
        return True

    def _install_into(self, one: Installed) -> None:
        name = one.program.name
        tool = one.app / "Contents" / "Resources" / "app" / "bin" / one.program.tool
        if not tool.is_file():
            raise CannotConnect(
                f"This copy of {name} has lost the tool that installs extensions."
                f" Install {name} again, then try once more."
            )
        package = self._part(
            f"cortex-somatic-{__version__}.vsix", f"apps/vscode_extension/cortex-somatic-{__version__}.vsix"
        )
        if not package.is_file():
            raise _incomplete(package)
        try:
            _run([str(tool), "--install-extension", str(package), "--force"], _INSTALLS_WITHIN)
        except subprocess.TimeoutExpired as error:
            raise CannotConnect(
                f"{name} did not finish within a minute. Quit it, then try again."
            ) from error
        except (OSError, subprocess.SubprocessError) as error:
            logger.exception("%s did not take the extension: %s", name, _said(error))
            raise CannotConnect(
                f"{name} did not take the extension. Quit {name}, then try again."
            ) from error

    def _part(self, packaged: str, source: str) -> Path:
        """Something that comes with Cortex, in the app or in a checkout of its source."""

        return self._app / "Contents" / "Resources" / packaged if self._packaged else _SOURCE / source


def _incomplete(missing: Path) -> CannotConnect:
    logger.error("A part of Cortex is missing: %s", missing)
    return CannotConnect("A part of this copy of Cortex is missing. Download it again, then try once more.")


def _run(command: Sequence[str], within: float) -> None:
    subprocess.run(command, capture_output=True, text=True, timeout=within, check=True)


def _said(error: Exception) -> str:
    said = getattr(error, "stderr", None) or getattr(error, "stdout", None)
    return str(said or error).strip()[:2_000]


__all__ = ["APP", "MISPLACED", "CannotConnect", "Installed", "Mac", "ThisMac"]
