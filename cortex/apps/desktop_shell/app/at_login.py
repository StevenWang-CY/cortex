"""Whether macOS opens Cortex when somebody logs in.

macOS remembers it and shows it in System Settings, where it can be changed as well. So it is
asked each time. A Cortex that is no app of its own, as while it is being developed, cannot be
opened like that.
"""

from __future__ import annotations

import logging
from typing import Any, Final

import objc

from cortex.apps.desktop_shell.views.settings.general import Login
from cortex.libs.utils.platform import is_own_home

logger = logging.getLogger(__name__)

_FRAMEWORK: Final = "/System/Library/Frameworks/ServiceManagement.framework"
_STATES: Final[dict[int, Login]] = {0: "off", 1: "on", 2: "held back"}
"""``SMAppServiceStatus``. The one that is missing means that macOS knows no such app."""
_WITH_AN_ERROR: Final = {
    "retval": {"type": objc._C_NSBOOL}, "arguments": {2: {"type": b"o^@", "null_accepted": True}},
}
_REFUSED: Final = "macOS did not take it."


def _service() -> Any:
    """``SMAppService`` for this app."""

    if not is_own_home():
        raise ValueError("a home that was made up")
    objc.loadBundle("ServiceManagement", {}, bundle_path=_FRAMEWORK)
    for name in (b"registerAndReturnError:", b"unregisterAndReturnError:"):
        objc.registerMetaDataForSelector(b"SMAppService", name, _WITH_AN_ERROR)
    return objc.lookUpClass("SMAppService")


def now() -> Login | None:
    """How it is, or ``None`` if this Cortex cannot be opened like that."""

    try:
        return _STATES.get(int(_service().mainAppService().status()))
    except (objc.error, ValueError, AttributeError) as error:
        logger.warning("macOS does not say whether Cortex opens at login: %s", error)
        return None


def wish(on: bool) -> tuple[Login | None, str]:
    """Ask for it, or for its end. Says how it is then, and why it is not as wished."""

    try:
        service = _service().mainAppService()
        done, error = service.registerAndReturnError_(None) if on else service.unregisterAndReturnError_(None)
    except (objc.error, ValueError, AttributeError) as failure:
        logger.warning("macOS cannot be asked to open Cortex at login: %s", failure)
        return now(), _REFUSED
    is_now = now()
    if done or is_now == ("on" if on else "off") or (on and is_now == "held back"):
        return is_now, ""
    logger.warning("macOS did not take it: %s", error)
    return is_now, _REFUSED


def show_the_list() -> None:
    """In System Settings, where what opens at login is allowed."""

    try:
        _service().openSystemSettingsLoginItems()
    except (objc.error, ValueError, AttributeError) as error:
        logger.warning("System Settings do not open: %s", error)


__all__ = ["now", "show_the_list", "wish"]
