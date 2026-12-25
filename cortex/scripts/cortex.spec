# -*- mode: python ; coding: utf-8 -*-
"""Cortex.app: what goes into it, and what macOS is told about it.

    pyinstaller cortex/scripts/cortex.spec --noconfirm --clean

``build_macos_app.sh`` calls this, signs the result and packs it. PyInstaller follows every
import, also one inside a function, so nothing is named here but what no import shows.
"""

import os
import tomllib
from pathlib import Path

from cortex.scripts.notices import notices

ROOT = Path(os.environ.get("CORTEX_ROOT", os.getcwd()))
CORTEX = ROOT / "cortex"
# Installed in editable form, which PyInstaller cannot be relied on to follow.
COUNTERMAND = str(ROOT / "packages" / "countermand" / "src")

with (CORTEX / "pyproject.toml").open("rb") as _file:
    CORTEX_VERSION = tomllib.load(_file)["project"]["version"]

# Folders below Contents/Resources. Nothing of the machine it is built on is among them, and no
# ``.env``: what holds when nobody has chosen anything stands in defaults.yaml alone.
datas = [
    (str(CORTEX / "libs" / "config" / "defaults.yaml"), "cortex/libs/config"),
    # Only the steps themselves. The folder may hold __pycache__ with paths of this machine.
    (str(CORTEX / "storage" / "migrations" / "*.sql"), "cortex/storage/migrations"),
    (str(CORTEX / "assets" / "fonts"), "cortex/assets/fonts"),
    (str(CORTEX / "assets" / "icons"), "cortex/assets/icons"),
    # Both extensions. "Programs" in the settings hands them to the browser and the editor.
    (str(CORTEX / "apps" / "browser_extension" / "build" / "chrome-mv3-prod"), "browser_extension_chrome"),
    (str(CORTEX / "apps" / "browser_extension" / "build" / "edge-mv3-prod"), "browser_extension_edge"),
    (str(CORTEX / "apps" / "vscode_extension" / f"cortex-somatic-{CORTEX_VERSION}.vsix"), "."),
]

# Read as a folder of files, and imported by nobody.
hiddenimports = ["cortex.storage.migrations"]

# Whoever builds has these, and a library that is needed names them for people who write code.
excludes = ["mypy", "pygments", "_pytest", "pytest", "rich", "tkinter"]

# What comes along with Qt and nobody here uses: its words in thirty languages, pictures that
# are no PNG, and a network of its own.
_QT = "PySide6/Qt"
_UNUSED = (
    f"{_QT}/translations/", f"{_QT}/plugins/generic/", f"{_QT}/plugins/iconengines/",
    f"{_QT}/plugins/imageformats/", f"{_QT}/plugins/networkinformation/", f"{_QT}/plugins/tls/",
    f"{_QT}/lib/QtNetwork.", f"{_QT}/lib/QtSvg.", "PySide6/QtNetwork.", "QtNetwork", "QtSvg",
)


def used(entries):
    return [entry for entry in entries if not entry[0].startswith(_UNUSED)]


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

a = Analysis(
    [str(CORTEX / "apps" / "desktop_shell" / "bootstrap.py")],
    pathex=[str(ROOT), COUNTERMAND],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# Chrome and Edge start this one themselves and speak with it over stdin and stdout, so it is
# a program for a console. It shares the libraries of the app and has few modules of its own.
native_host_a = Analysis(
    [str(CORTEX / "scripts" / "native_host.py")],
    pathex=[str(ROOT), COUNTERMAND],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

a.binaries, a.datas = used(a.binaries), used(a.datas)

# With what others have made goes the licence under which it may. If one is missing, this ends here.
# What PyInstaller has put together itself lies in ``workpath``, and is all from Python.
_packed = [
    source
    for part in (a, native_host_a)
    for entries in (part.scripts, part.pure, part.binaries, part.datas)
    for _, source, _ in entries
    if source and source != "-" and not source.startswith(workpath)  # noqa: F821
]
_notices = Path(workpath) / "NOTICES.txt"  # noqa: F821
_notices.write_text(notices(_packed), encoding="utf-8")
a.datas += [
    (path.name, str(path), "DATA") for path in (_notices, ROOT / "NOTICE", ROOT / "LICENSE")
]

pyz = PYZ(a.pure, a.zipped_data)
native_host_pyz = PYZ(native_host_a.pure, native_host_a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Cortex",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    target_arch=os.environ.get("CORTEX_ARTIFACT_ARCH") or None,
    codesign_identity=None,
    entitlements_file=None,  # Signing handled by build_macos_app.sh
)

native_host_exe = EXE(
    native_host_pyz,
    native_host_a.scripts,
    [],
    exclude_binaries=True,
    name="CortexNativeHost",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    target_arch=os.environ.get("CORTEX_ARTIFACT_ARCH") or None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    native_host_exe,
    a.binaries,
    a.datas,
    native_host_a.binaries,
    native_host_a.datas,
    strip=False,
    upx=False,
    name="Cortex",
)

app = BUNDLE(
    coll,
    name="Cortex.app",
    icon=str(CORTEX / "assets" / "cortex.icns"),
    bundle_identifier="com.cortex.daemon",
    info_plist={
        "CFBundleName": "Cortex",
        "CFBundleDisplayName": "Cortex",
        "CFBundleIdentifier": "com.cortex.daemon",
        "CFBundleVersion": CORTEX_VERSION,
        "CFBundleShortVersionString": CORTEX_VERSION,
        # macOS asks for two things, and says these words then. For the camera, when a look is
        # wanted.
        "NSCameraUsageDescription": (
            "To show you your breath and pulse, and, if you switch that on, to see whether you "
            "are there and look at the screen while you work. No picture is kept or sent."
        ),
        # For the network at home, when Macs are linked through a relay that stands there.
        "NSLocalNetworkUsageDescription": (
            "To reach your own relay, through which your Macs share a day. Nothing else is "
            "looked for."
        ),
        # A phone says that it is one. Cortex never opens the camera of a phone, and without
        # this macOS would list it like one that hangs on the Mac.
        "NSCameraUseContinuityCameraDeviceType": True,
        "LSUIElement": False,  # Show in Dock
        # COLLECT takes ``console`` from the last program it is given, and BUNDLE makes
        # ``LSBackgroundOnly`` of it: no icon in the Dock, and windows that never get the
        # keyboard. What stands here goes before that.
        "LSBackgroundOnly": False,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "14.0",
    },
)
