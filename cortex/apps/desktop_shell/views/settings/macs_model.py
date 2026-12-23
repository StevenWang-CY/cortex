"""What the page "Your Macs" knows: the latest document, and what somebody has done about it.

They may have begun to type something, or pressed something that has no answer yet or came to
nothing. A document answers what it shows. Most of them are about something else, and leave all
of this as it is. There is no Qt in here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cortex.apps.desktop_shell.views.settings.linking import (
    GiveKey,
    Help,
    HideCode,
    Leave,
    LetIn,
    MacsPress,
    Rename,
    Share,
    ShowCode,
    SpeakApart,
    StopWaiting,
    Unlink,
    UseCode,
)
from cortex.apps.desktop_shell.views.settings.macs_sight import Doing, still
from cortex.libs.schemas.views import MacsView

WRONG_KEY: Final = "The relay does not take this one either."


@dataclass(slots=True)
class _Pressed:
    press: MacsPress
    then: MacsView
    """The document it was pressed on."""
    dialled: bool = False
    """Cortex has gone to the relay since."""


def subject(press: MacsPress) -> str:
    """What a press is about. Of each there is one press at a time."""

    match press:
        case Share(what):
            return what
        case Unlink(mac):
            return f"mac {mac}"
        case ShowCode() | UseCode() | GiveKey():
            return "beginning"
        case SpeakApart():
            return "apart"
        case Rename():
            return "name"
        case Leave():
            return "leaving"
        case LetIn():
            return "door"
        case HideCode():
            return "code"
        case StopWaiting():
            return "waiting"
        case Help():
            return "trouble"


def _shows(view: MacsView, pressed: _Pressed) -> bool:
    """Whether what was pressed can be seen in a document. Most of them are about something else."""

    then = pressed.then
    match pressed.press:
        case Share(what, on):
            return bool(getattr(view, f"shares_{what}") is on)
        case SpeakApart(on):
            return view.speaks_apart is on
        case Rename():
            # Cortex may have shortened it.
            return _own_name(view) != _own_name(then)
        case Unlink(mac):
            return all(one.unlinking for one in view.macs if one.id == mac)
        case Leave():
            return len(view.macs) < 2
        case LetIn():
            return view.arrival != then.arrival
        case ShowCode():
            return view.invitation is not None
        case HideCode():
            return view.invitation != then.invitation
        case UseCode():
            return view.state == "joining" or _link(view) != _link(then)
        case StopWaiting():
            return view.state != "joining"
        case GiveKey():
            return view.state == "connected"
        case Help():
            # Whether it has helped can be seen when Cortex has tried.
            other = (view.state, view.trouble) != (then.state, then.trouble)
            return view.state != "connecting" and (pressed.dialled or other)


def _own_name(view: MacsView) -> str:
    return next((mac.label for mac in view.macs if mac.here), "")


def _link(view: MacsView) -> tuple[str, frozenset[str]]:
    return view.relay, frozenset(mac.id for mac in view.macs)


class Latest:
    """Of everything that is about the Macs, how it is now."""

    def __init__(self) -> None:
        self.view: MacsView | None = None
        self._still: MacsView | None = None
        """The same, without the attempts that nobody has to watch."""
        self.doing: Doing = ""
        self.under_the_trouble = False
        """Where that is done: under the trouble that it is to end, or under the list that is to
        grow. It stays there, whatever the trouble does meanwhile."""
        self._was_linked = False
        self._waits: dict[str, _Pressed] = {}
        self._refused: dict[str, tuple[_Pressed, str]] = {}

    # -- what happens -------------------------------------------------------

    def hear(self, view: MacsView, *, anew: bool = False) -> bool:
        """Take in a document. An older one says nothing about now, unless Cortex has begun
        ``anew``. Says whether it was taken."""

        if self.view is not None and view.rev < self.view.rev and not anew:
            return False
        self.view, self._still = view, still(None if anew else self._still, view)
        if view.state == "connecting":
            for pressed in (*self._waits.values(), *(one for one, _ in self._refused.values())):
                pressed.dialled = True
        self._waits = {name: one for name, one in self._waits.items() if not _shows(view, one)}
        self._refused = {name: one for name, one in self._refused.items() if not _shows(view, one[0])}
        if self._ends(view):
            self.begin("")
        self._follow_the_key(view)
        return True

    def _ends(self, view: MacsView) -> bool:
        """Whether a document answers what somebody has begun. That the line to the relay comes
        and goes is no answer: whoever types goes on typing."""

        act = view.trouble.act if view.trouble is not None else None
        settled = view.state in ("alone", "connected")
        match self.doing:
            case "beginning" | "entering":
                meets = view.invitation is not None or view.arrival is not None or view.state == "joining"
                return meets or (len(view.macs) > 1 and not self._was_linked)
            case "again":
                return settled and act != "link_again"
            case "giving the key":
                return settled and act != "door_key"
        return False

    def _follow_the_key(self, view: MacsView) -> None:
        """Cortex goes to the relay with the new key at once. If it is sent away again, that says so."""

        given = self._waits.get("beginning")
        if given is None or not isinstance(given.press, GiveKey) or not given.dialled:
            return
        if view.state != "connecting" and view.trouble is not None and view.trouble.act == "door_key":
            self.refuse(WRONG_KEY, given.press)

    def begin(self, doing: Doing) -> None:
        """What somebody would like to do next, or nothing any more."""

        self.doing = doing
        self._refused.pop("beginning", None)
        if doing in ("again", "giving the key", ""):
            self.under_the_trouble = doing != ""
        self._was_linked = self.view is not None and len(self.view.macs) > 1

    def press(self, press: MacsPress) -> str:
        """It waits for a document that shows it. Says what it is about."""

        about = subject(press)
        self._refused.pop(about, None)
        if self.view is not None:
            self._waits[about] = _Pressed(press, self.view)
        return about

    def refuse(self, why: str, press: MacsPress | None = None) -> None:
        """``press`` came to nothing, or without one whatever still waits. All that is as the
        latest document says."""

        for about in [subject(press)] if press is not None else [*self._waits]:
            pressed = self._waits.pop(about, None)
            if pressed is None and press is not None and self.view is not None:
                pressed = _Pressed(press, self.view)
            if pressed is not None:
                self._refused[about] = pressed, why

    def put_away(self) -> None:
        """Somebody has read what came to nothing, and has gone elsewhere."""

        self._refused.clear()

    def lose(self) -> None:
        """Cortex has stopped, and with it whatever was pressed. What is being typed stays."""

        self._waits.clear()
        self._refused.clear()

    # -- questions ----------------------------------------------------------

    def waits_for(self, about: str) -> MacsPress | None:
        pressed = self._waits.get(about)
        return pressed.press if pressed is not None else None

    def why_not(self, about: str) -> str:
        return self._refused[about][1] if about in self._refused else ""

    def shown(self) -> MacsView | None:
        """What there is to draw: the document with what was just chosen, as it will be if nobody
        objects."""

        view = self._still
        if view is None:
            return None
        changes: dict[str, object] = {}
        for press in (pressed.press for pressed in self._waits.values()):
            match press:
                case Share(what, on):
                    changes[f"shares_{what}"] = on
                case SpeakApart(on):
                    changes["speaks_apart"] = on
                case Rename(label):
                    changes["macs"] = tuple(
                        mac.model_copy(update={"label": label}) if mac.here else mac for mac in view.macs
                    )
        return view.model_copy(update=changes)


__all__ = ["WRONG_KEY", "Latest", "subject"]
