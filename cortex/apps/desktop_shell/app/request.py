"""One request to Claude, wherever somebody reads it, and what its page is joined to."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.pages import Shared
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.libs.schemas.views import RequestView


def a_request(shared: Shared, page: RequestPage, hear: Callable[[RequestView], None]) -> None:
    """One request to Claude, wherever somebody reads it. Each answer over HTTP is a document like
    those that come by themselves, and ``hear`` takes both."""

    def failed(error: Exception) -> None:
        begun = error.begun if isinstance(error, over_http.Refused) else True
        page.apply_silence(over_http.why(error), begun=begun)

    def prepare(letter: dict[str, Any]) -> None:
        shared.errands.run(page, partial(over_http.prepare_request, shared.config, letter), hear, failed)

    def send(name: str) -> None:
        shared.errands.run(page, partial(over_http.send_request, shared.config, name), hear, failed)

    def drop(name: str) -> None:
        nobody = _nobody_waits
        shared.errands.run(page, partial(over_http.drop_request, shared.config, name), nobody, nobody)

    page.wanted.connect(prepare)
    page.sent.connect(send)
    page.closed.connect(drop)
    page.agreed.connect(lambda name: shared.cortex.change({"go_ahead": name}))


def _nobody_waits(_: object) -> None:
    """What was not taken away is over in a few minutes by itself."""


__all__ = ["a_request"]
