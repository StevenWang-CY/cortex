"""The desktop, a browser and an editor that are connected to a daemon, without any of them.

They go through the daemon's own server, prove who they are, answer its questions, draw
its documents, and carry out its commands with the real ``countermand.Participant``. Only
what a person would see of them is played: tabs, and the file in front.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Self
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

from countermand.journal import Change, Inverse, Journal, Kept
from countermand.participant import (
    Absent,
    Do,
    Gone,
    Left,
    Made,
    Moment,
    Participant,
    Ready,
    Refused,
    Report,
    Standing,
    Stuck,
    Undone,
    Unmade,
    Unsure,
)

from cortex.application.clock import Clock
from cortex.libs.schemas.intervention_transaction import (
    InterventionApplyCommand,
    InterventionRestoreCommand,
)
from cortex.libs.schemas.views import DayView, SuggestionView
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.tests.simulation.wire import (
    batch_of,
    confirmed,
    read_do,
    read_undo,
    released,
    word_receipt,
)
from cortex.tests.support.socket import Peer, until


class Surface(Peer):
    """Draws what Cortex says, and presses what is on it."""

    def __init__(self, kind: str, name: str) -> None:
        super().__init__(None, kind, name)
        self.views: list[SuggestionView] = []
        """Every document about a suggestion, in the order in which it came."""
        self.days: list[DayView] = []
        self._unread: list[dict[str, Any]] | None = None

    async def comes(self, server: WebSocketServer | None = None) -> Self:
        """It is there when it has been told how things stand."""

        before = len(self.days)
        await super().comes(server)
        await until(lambda: len(self.days) > before)
        return self

    def hang(self) -> None:
        """From now on it takes what it is sent and does nothing with it."""

        self._unread = []

    def go_on(self, *, only: str = "") -> None:
        """Do all of it, in the order in which it came. Or ``only`` what is of this kind, and
        go on hanging."""

        unread, self._unread = self._unread or [], None
        for frame in unread:
            if not only or frame["type"] == only:
                self.hear(frame)
        if only:
            self._unread = [frame for frame in unread if frame["type"] != only]

    @property
    def missing(self) -> list[dict[str, Any]]:
        """What has come since it hangs, and waits to be done."""

        return list(self._unread or ())

    def missed(self, what: str) -> bool:
        """Something of this kind has come and waits to be done."""

        return any(frame["type"] == what for frame in self.missing)

    def forgets_what_it_missed(self) -> None:
        """It has crashed, and begins again with an empty inbox."""

        self._unread = None

    def hear(self, frame: dict[str, Any]) -> None:
        if self._unread is not None:
            self._unread.append(frame)
            return
        super().hear(frame)
        if frame["type"] == "SUGGESTION_VIEW":
            self.views.append(SuggestionView.model_validate(frame["payload"]))
        elif frame["type"] == "DAY_VIEW":
            self.days.append(DayView.model_validate(frame["payload"]))

    # -- what somebody sees and presses ----------------------------------

    @property
    def cards(self) -> list[SuggestionView]:
        """The first document of every suggestion there was."""

        return list({view.id: view for view in reversed(self.views)}.values())[::-1]

    @property
    def card(self) -> SuggestionView:
        """What it shows now, or showed last."""

        return self.views[-1]

    async def sees(self, phase: str) -> SuggestionView:
        await until(lambda: self.views and self.card.phase == phase)
        return self.card

    async def press(self, act: str, card: SuggestionView | None = None) -> SuggestionView:
        """Press a button, and wait until the card has an answer to it."""

        card, before = card or self.card, len(self.views)
        self.say(
            "SUGGESTION_ACT", id=card.id, act=act, manifest_sha256=card.manifest_sha256,
            step_ids=card.step_ids, request_id=uuid4().hex,
        )  # fmt: skip
        await until(lambda: len(self.views) > before)
        return self.card


class Window(Surface):
    """The desktop app."""

    def __init__(self, name: str = "desktop_1") -> None:
        super().__init__("desktop", name)

    @property
    def day(self) -> DayView:
        return self.days[-1]


class Program(Surface):
    """One program that makes changes. A subclass says which."""

    executor = ""

    def __init__(self, clock: Clock, kind: str, name: str) -> None:
        super().__init__(kind, name)
        self._clock = clock
        self.asked = 0
        """How often somebody wanted to know what it has in front of it."""
        self.answers_questions = True
        self.is_in_front = False
        """It has said so, and says what else it shows from then on."""
        self.undone: list[str] = []
        """The undos it was asked for, by their names."""
        self.kept = Kept()
        self.wake()

    def wake(self) -> None:
        """Begin again with what was kept."""

        self.journal = Journal(self.kept, keep=self._keep)
        self.participant = Participant(self.journal, effects=self, host=self)

    def hear(self, frame: dict[str, Any]) -> None:
        hangs = self._unread is not None
        super().hear(frame)
        if hangs:
            return
        payload = frame["payload"]
        match frame["type"]:
            case "CONTEXT_REQUEST":
                self.asked += 1
                if self.answers_questions:
                    self.say("CONTEXT_RESPONSE", frame["correlation_id"], **self.context())
            case "WORKSPACE_REPORT" if self.answers_questions:
                self.say("WORKSPACE_REPORT", frame["correlation_id"], **self.workspace())
            case "INTERVENTION_APPLY":
                command = InterventionApplyCommand.model_validate(payload)
                self.participant.connected(str(command.authorization.boot_id))
                self.participant.do(read_do(command, self.executor))
            case "INTERVENTION_RESTORE":
                back = InterventionRestoreCommand.model_validate(payload)
                self.undone.append(back.restore_id)
                self.participant.undo(read_undo(back, self.name))
            case "INTERVENTION_TRANSACTION_STATE":
                self.participant.heard(confirmed(payload, self.journal))
                self.participant.release(released(payload, self.journal))

    # -- what a participant needs ----------------------------------------

    def _keep(self, change: Change) -> None:
        self.kept = self.kept.after(change)

    def clock(self) -> Moment:
        return Moment(self._clock.unix_ms(), self._clock.monotonic_ns())

    def gate(self, command: Do) -> Refused | None:
        return None

    def word(self, report: Report) -> dict[str, Any]:
        return word_receipt(
            report,
            boot_id=UUID(bytes=hashlib.md5(self.name.encode()).digest()),
            now=self.clock(),
            receipt_id=f"rcpt_{uuid4().hex}",
        )

    def send(self, body: Any) -> None:
        self.say("INTERVENTION_RECEIPT", **batch_of(body).model_dump(mode="json"))

    def trouble(self, error: Exception) -> None:
        raise AssertionError("a program could not finish what it was doing") from error

    # -- what each program does its own way ------------------------------

    def context(self) -> dict[str, Any]:
        raise NotImplementedError

    def workspace(self) -> dict[str, Any]:
        """What could be carried on elsewhere. ``{}`` says that nothing is known."""

        return {}

    def prepare(self, act: Any) -> Ready | Refused:
        raise NotImplementedError

    def make(
        self, act: Any, inverse: Inverse, amend: Callable[[Inverse], None]
    ) -> Made | Unmade | Unsure:
        raise NotImplementedError

    def find(self, inverse: Inverse) -> Standing | Absent | Unsure:
        raise NotImplementedError

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        raise NotImplementedError


@dataclass
class Tab:
    id: int
    title: str
    address: str
    kind: str = "other"

    @property
    def page(self) -> str:
        return hashlib.sha256(self.address.encode()).hexdigest()[:16]

    @property
    def site(self) -> str:
        parts = urlsplit(self.address)
        return f"{parts.scheme}://{parts.netloc}"


class Browser(Program):
    """Chrome with the extension. It opens a tab, or brings one to the front."""

    executor = "browser"

    def __init__(self, clock: Clock, *tabs: Tab, name: str = "browser_profile_1") -> None:
        super().__init__(clock, "chrome", name)
        self.tabs = list(tabs)
        self.front = self.tabs[0] if self.tabs else None
        self._last = max((tab.id for tab in self.tabs), default=0)

    @property
    def addresses(self) -> list[str]:
        return [tab.address for tab in self.tabs]

    def shows(self, title: str) -> None:
        """Somebody clicks on a tab."""

        self.front = next(tab for tab in self.tabs if tab.title == title)

    def comes_to_the_front(self, title: str = "") -> None:
        """The same, and the browser says so by itself. Without a name it says that somebody has
        gone to another program."""

        self.is_in_front = bool(title)
        if title:
            self.shows(title)
        self._says_what_it_shows()

    def _says_what_it_shows(self) -> None:
        there = self.is_in_front and self.front is not None
        self.say("IN_FRONT", **({"tab": self._describe(self.front)} if there else {}))

    def _describe(self, tab: Tab) -> dict[str, Any]:
        return {
            "tab_id": tab.id, "page": tab.page, "title": tab.title, "url": tab.site,
            "tab_type": tab.kind, "is_active": tab is self.front,
        }  # fmt: skip

    def context(self) -> dict[str, Any]:
        front = self.front
        return {
            "browser_context": {
                "active_tab_title": front.title if front else "",
                "active_tab_url": front.site if front else "",
                "all_tabs": [self._describe(tab) for tab in self.tabs],
            }
        }

    def prepare(self, act: Any) -> Ready | Refused:
        meant = act.parameters["suggested_action"]
        before = self.front.id if self.front else None
        if act.capability != "highlight_tab":
            return Ready({"before": before})
        named = meant["metadata"]
        there = self._tab(named["tab_id"])
        if there is None or there.page != named["page"]:
            return Refused("gone", "That tab is not there any more")
        return Ready({"before": before, "tab": there.id, "mine": False})

    def make(
        self, act: Any, inverse: Inverse, amend: Callable[[Inverse], None]
    ) -> Made | Unmade | Unsure:
        meant = act.parameters["suggested_action"]
        if act.capability == "highlight_tab":
            self.front = self._tab(inverse["tab"])
            if self.is_in_front:
                self._says_what_it_shows()
            return Made("It is in front", {"tab": inverse["tab"]})
        address = meant["target"]
        if act.capability == "search_error":
            address = f"https://www.google.com/search?q={quote(meant['target'])}"
        self._last += 1
        opened = Tab(self._last, meant["label"], address)
        self.tabs.append(opened)
        self.front = opened
        if self.is_in_front:
            self._says_what_it_shows()
        amend({**inverse, "tab": opened.id, "mine": True})
        return Made("Opened", {"tab": opened.id})

    def find(self, inverse: Inverse) -> Standing | Absent | Unsure:
        return Standing(inverse) if self._tab(inverse.get("tab")) else Absent()

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        there = self._tab(inverse["tab"])
        if there is None:
            return Gone("It was closed already", None)
        if inverse["mine"]:
            self.tabs.remove(there)
        self.front = self._tab(inverse["before"])
        return Undone("As it was before", {"tab": there.id})

    def _tab(self, number: object) -> Tab | None:
        return next((tab for tab in self.tabs if tab.id == number), None)


@dataclass
class Open:
    path: str
    first: int = 1
    last: int = 40
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    code: str = ""
    """What can be seen of it."""


class Editor(Program):
    """VS Code with the extension. It shows a line of a file. ``repository`` lies in ``folder``, or
    where the first file is."""

    executor = "editor"

    def __init__(
        self, clock: Clock, path: str, first: int = 70, last: int = 110,
        name: str = "editor_window_1", repository: str = "", folder: str = "",
    ) -> None:  # fmt: skip
        super().__init__(clock, "vscode", name)
        self.file = Open(path, first, last)
        self.repository = repository
        self.folder = f"{folder or path.rpartition('/')[0]}/"
        self.used = 0
        """When somebody was in this window last. Unix milliseconds."""

    def finds(self, message: str, line: int, *, source: str = "", code: str = "") -> None:
        """A language server reports an error in the file in front."""

        self.file.diagnostics.append(
            {"severity": "error", "message": message, "line": line, "source": source, "code": code}
        )

    def context(self) -> dict[str, Any]:
        return {
            "editor_context": {
                "file_path": self.file.path,
                "visible_range": [self.file.first, self.file.last],
                "diagnostics": self.file.diagnostics,
                "visible_code": self.file.code,
            },
            "used_at_unix_ms": self.used,
        }

    def workspace(self) -> dict[str, Any]:
        return {"repositories": [self.repository]} if self.repository else {}

    def comes_to_the_front(self, *, gone: bool = False) -> None:
        """Somebody works in this window, and it says so by itself. Or they are ``gone``."""

        self.is_in_front = not gone
        if gone:
            self.say("IN_FRONT")
            return
        self.used, path = self._clock.unix_ms(), self.file.path
        if self.repository:
            path = path.removeprefix(self.folder)
        self.say("IN_FRONT", file={"repository": self.repository, "path": path})

    def says_step(self, what: str = "saved") -> None:
        """Somebody has saved, or something they had started has ended."""

        self.say("STEP", what=what)

    def prepare(self, act: Any) -> Ready | Refused:
        return Ready({"path": self.file.path, "first": self.file.first, "last": self.file.last})

    def make(
        self, act: Any, inverse: Inverse, amend: Callable[[Inverse], None]
    ) -> Made | Unmade | Unsure:
        meant = act.parameters["suggested_action"]
        if act.capability == "open_workspace_file":
            path, line = meant["target"], meant["metadata"]["line"]
        else:
            path, _, line = meant["target"].rpartition(":")
        self.file = Open(path, int(line), int(line) + 40)
        if self.is_in_front:
            self.comes_to_the_front()
        amend({**inverse, "shown": path})
        return Made("Shown", {"path": path})

    def find(self, inverse: Inverse) -> Standing | Absent | Unsure:
        return Standing(inverse) if self.file.path == inverse.get("shown") else Absent()

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        self.file = Open(inverse["path"], inverse["first"], inverse["last"])
        return Undone("As it was before", {"path": inverse["path"]})


__all__ = ["Browser", "Editor", "Mapping", "Open", "Program", "Surface", "Tab", "Window", "until"]
