"""Write how Finder shows the disk image: a small window with two large icons side by side.

    uv run --with ds_store python -m cortex.scripts.arrange_disk_image

Finder keeps this in a file of its own, ``.DS_Store``, in the folder that it shows. It is
made once and kept in the repository, so that a release needs neither Finder nor another
tool, and looks the same wherever it was built. There is no picture behind the icons on
purpose: Finder writes their names in white at night and in black by day, and no picture
suits both.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

ARRANGED: Final = Path(__file__).resolve().parents[1] / "assets" / "disk-image.DS_Store"
WINDOW: Final = "{{360, 260}, {560, 372}}"
"""From the lower left of the screen, and how large with its title bar."""
PLACES: Final = {"Cortex.app": (148, 156), "Applications": (412, 156)}
"""The middle of each icon. The way goes from left to right, like a day."""
_ICON: Final = 128.0
_NAME: Final = 13.0


def arrange(file: Path) -> None:
    import ds_store

    file.unlink(missing_ok=True)
    with ds_store.DSStore.open(str(file), "w+") as settings:
        settings["."]["bwsp"] = {
            "WindowBounds": WINDOW, "SidebarWidth": 0, "ShowSidebar": False,
            "ContainerShowSidebar": False, "ShowToolbar": False, "ShowStatusBar": False,
            "ShowPathbar": False, "ShowTabView": False, "PreviewPaneVisibility": False,
        }
        settings["."]["icvp"] = {
            "viewOptionsVersion": 1, "arrangeBy": "none", "iconSize": _ICON, "textSize": _NAME,
            "labelOnBottom": True, "showIconPreview": False, "showItemInfo": False,
            "gridSpacing": 100.0, "gridOffsetX": 0.0, "gridOffsetY": 0.0,
            "scrollPositionX": 0.0, "scrollPositionY": 0.0, "backgroundType": 0,
            "backgroundColorRed": 1.0, "backgroundColorGreen": 1.0, "backgroundColorBlue": 1.0,
        }
        settings["."]["icvl"] = (b"type", b"icnv")
        settings["."]["vSrn"] = ("long", 1)
        for name, place in PLACES.items():
            settings[name]["Iloc"] = place


if __name__ == "__main__":
    arrange(ARRANGED)
    print(ARRANGED)
