"""The preferences of the app, as a dictionary, and the store that is kept in them."""

from __future__ import annotations

from collections.abc import Callable, Iterator, MutableMapping
from typing import Any

from PySide6.QtCore import QSettings

from cortex.apps.desktop_shell.views.settings.store import Letter, Store


class Preferences(MutableMapping[str, Any]):
    """What this app keeps on this Mac between two starts.

    Whoever builds the app opens the settings of Qt and hands them in, so that nothing else
    can reach the real ones by accident.
    """

    def __init__(self, settings: QSettings) -> None:
        self._settings = settings

    def __getitem__(self, name: str) -> Any:
        if not self._settings.contains(name):
            raise KeyError(name)
        return self._settings.value(name)

    def __setitem__(self, name: str, value: Any) -> None:
        self._settings.setValue(name, value)

    def __delitem__(self, name: str) -> None:
        if not self._settings.contains(name):
            raise KeyError(name)
        self._settings.remove(name)

    def __iter__(self) -> Iterator[str]:
        return iter(self._settings.allKeys())

    def __len__(self) -> int:
        return len(self._settings.allKeys())

    def written(self) -> bool:
        """Put all of it onto the disk. Qt says nothing by itself if that does not work, and once
        it has not, this says no until the app is opened again."""

        self._settings.sync()
        return self._settings.status() is QSettings.Status.NoError


def open_store(settings: QSettings, send: Callable[[Letter], None]) -> Store:
    """The one store of the app. ``send`` brings a letter to the daemon."""

    preferences = Preferences(settings)
    return Store(preferences, send, written=preferences.written)


__all__ = ["Preferences", "open_store"]
