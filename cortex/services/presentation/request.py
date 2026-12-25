"""A request to Claude in words: what would go, what came of it, and what has gone.

Of a request that somebody has sent there are three things to say when no answer comes: it did not
go, it went, or nobody can tell. They are never mixed up. Whoever asks Claude says with every
reason which of them it was.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import ceil
from types import MappingProxyType
from typing import Final, Literal

from cortex.libs.llm.models import MODELS
from cortex.libs.llm.providers import Route
from cortex.libs.ports.spending import MICROS, Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Went
from cortex.libs.schemas.privacy import Standing
from cortex.libs.schemas.views import RequestView, WentRow, WentView
from cortex.services.llm_engine.facts import Outbound
from cortex.services.presentation.words import LOOKED_ON, Calendar, count, sentence

# -- one request --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Seen:
    """A request that somebody can read, and all that there is to say beside it."""

    outbound: Outbound = field(repr=False)
    way: Route
    most: int
    """Millionths of a dollar that it can cost."""
    room: Verdict
    """Whether so much can be paid now, and why not."""
    until: int
    """So long it can be sent, in Unix milliseconds."""


@dataclass(frozen=True, slots=True)
class Request:
    """Everything that is known about one request."""

    stands: Literal["preparing", "shown", "sending", "failed", "nothing", "gone"]
    """``shown``: somebody can read it. Whether it can still be sent is a matter of the time."""
    name: str = field(default="", repr=False)
    """Whoever has it can send the request, once."""
    about: str = ""
    """The suggestion it is about. Empty: it is an example."""
    rule: str = ""
    """Which of the two reasons that one had, as ``Facts`` calls it."""
    seen: Seen | None = field(default=None, repr=False)
    why: str = ""
    """Why there is nothing to read or no answer: a reason of ``PlannerError``, or of ``Asking``."""
    went: bool | None = None
    """Whether anything had left this Mac by then. ``None``: nobody knows."""


def tell_request(request: Request, now: int, *, rev: int, watched: bool = False) -> RequestView:
    """Compose the document for this moment. While others can see the screen, as ``watched`` says,
    there is not a word in it of what is somebody's own business."""

    told = _tell(request, now, rev)
    if watched and told.words:
        text = "What is said to Claude is hidden meanwhile."
        return RequestView(rev=rev, about=told.about, phase=told.phase, title=LOOKED_ON[0], text=text)
    return told


def _tell(request: Request, now: int, rev: int) -> RequestView:
    name = {"rev": rev, "id": request.name, "about": request.about}
    match request.stands:
        case "gone":
            return RequestView(**name, phase="gone", title="")
        case "preparing":
            text = "Cortex puts together what Claude would get. Nothing goes yet."
            return RequestView(**name, phase="preparing", title="One moment.", text=text)
        case "nothing" | "failed":
            trouble = what_happened(request.why, request.went)
            nothing = request.stands == "nothing"
            whole = RequestView(
                **name, phase=request.stands, text=trouble.text,
                title="There is nothing to read." if nothing else trouble.title,
                again=_ANEW if trouble.again else "",
            )  # fmt: skip
            return _with_the_words(whole, request)
        case "sending":
            whole = RequestView(**name, phase="sending", title="This is on its way to Claude.")
            return _with_the_words(whole, request)
    return _shown(name, request, now)


def _shown(name: Mapping[str, object], request: Request, now: int) -> RequestView:
    seen, is_example = request.seen, not request.about
    assert seen is not None
    over, note = now >= seen.until, ""
    if is_example:
        title, text, send = "An example of what Claude would get.", _AFTER_GO_AHEAD, "Go ahead"
    else:
        title, text, send = "This is what Claude would get.", _FOR_THE_CARD.format(
            what="problem" if request.rule == "hard problem" else "error"
        ), "Send it once"  # fmt: skip
        if seen.room.refuses:
            send, note = "", _OUT_OF_TOUCH if seen.room.why == "out of touch" else _NO_ROOM
    if over:
        send, note = "", "Its time is over." if is_example else "Its time is over. Nothing was sent."
    whole = RequestView.model_validate({
        **name, "phase": "over" if over else "shown", "title": title, "text": text, "send": send,
        "again": _ANEW if over else "", "note": note, "holds": _HOLDS if is_example and not over else "",
    })  # fmt: skip
    return _with_the_words(whole, request)


def _with_the_words(view: RequestView, request: Request) -> RequestView:
    seen = request.seen
    if seen is None:
        return view
    outbound, example = seen.outbound, not request.about
    has_code = request.rule != "hard problem" and view.phase in ("shown", "over")
    shown = view.model_copy(update={
        "words": outbound.words, "code": _CODE[outbound.code] if has_code else None,
        "secret": _secret(outbound.secrets, example=example),
    })  # fmt: skip
    if view.phase not in ("shown", "sending"):
        return shown
    cents = f"{'Each' if example else 'It'} can cost {_cents(seen.most / MICROS)} at most."
    whose = f"One like it goes to {reads(seen.way)}. " if example else ""
    return shown.model_copy(update={
        "keeps": f"{whose}{keeps(seen.way)} {cents}", "rules": seen.way.provider.rules,
    })  # fmt: skip


def reads(way: Route) -> str:
    """"Claude Sonnet 5.6 at Anthropic"."""

    return f"{MODELS[way.model].name} at {way.receiver}"


def keeps(way: Route) -> str:
    """How long a request is kept there, by their own word."""

    name = way.provider.name
    if way.agreed:
        return f"You have agreed with {name} that it keeps none of it. Cortex can’t check that."
    return f"{name} deletes it within {way.days} days." if way.days else f"{name} says that it keeps none of it."


def _secret(secrets: int, *, example: bool) -> str:
    """An example is about what would go unread, and nothing goes unread that had one in it."""

    if not secrets:
        return ""
    if example:
        there = "is one secret" if secrets == 1 else f"are {count(secrets, 'secret')}"
        return f"There {there} in it, so a request like this would stay here."
    return sentence(f"{count(secrets, 'secret')} {'was' if secrets == 1 else 'were'} taken out")


_FOR_THE_CARD: Final = (
    "Claude may have something better for the {what} on the card. If so, that comes on the card instead."
)
_AFTER_GO_AHEAD: Final = (
    "The error is made up, and stays here. After “Go ahead” Cortex asks like this about errors and hard"
    " problems, without showing you."
)
_CODE: Final = {
    "left out": "", "there": "", "none": "There is none now that belongs to it.",
    "made up": "There is none now, so these lines are made up.",
}
_HOLDS: Final = (
    "Never in a pause, while others can see this screen, or if Cortex takes something in it for a secret."
    " It does not know every one."
)

# -- why there was nothing ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class Trouble:
    title: str
    text: str
    again: bool = False
    """Whether something else may come of the same request if somebody tries it once more."""


_STAYED: Final = "It did not go."
_WENT: Final = "It went, and nothing came of it."
_WHO_KNOWS: Final = "Cortex can’t tell if it went."
_ANEW: Final = "Show it anew"
_NO_ROOM: Final = "There is no room for it below your limit."
_OUT_OF_TOUCH: Final = (
    "Your other Macs can’t be reached, so Cortex can’t tell what is left of the limit."
)

_TROUBLES: Final[Mapping[str, Trouble]] = MappingProxyType(
    {
        # Before anything has left this Mac.
        "claude_is_off": Trouble(_STAYED, "Claude is switched off."),
        "credentials_missing": Trouble(_STAYED, "Claude needs a key or a sign-in first."),
        "keychain_silent": Trouble(
            _STAYED, "The Keychain does not say whether there is a key. Unlock it first.", again=True
        ),
        "project_missing": Trouble(
            _STAYED, "Google asks which project pays, and this Mac names none."
        ),
        "not_there": Trouble(_STAYED, "The suggestion is over by now."),
        "too_late": Trouble(_STAYED, "Its time was over.", again=True),
        "budget_reached": Trouble(_STAYED, _NO_ROOM),
        "out_of_touch": Trouble(_STAYED, _OUT_OF_TOUCH, again=True),
        "budget_elsewhere": Trouble(
            _STAYED, "What is left of your limit is still with another of your Macs.", again=True
        ),
        "budget_unaccountable": Trouble(
            _STAYED, "Cortex can’t tell what was spent so far, so it spends nothing."
        ),
        "not_written_down": Trouble(
            _STAYED, "Cortex can’t write down what goes, so nothing does. The disk may be full."
        ),
        "no_connection": Trouble(
            _STAYED, "The other side could not be reached. This Mac may be offline.", again=True
        ),
        # Afterwards.
        "suggestion_over": Trouble(
            "The suggestion is over.",
            "Claude has answered, and that came too late for it. The answer is in Settings, under Claude.",
        ),
        "no_answer": Trouble(_WENT, "The connection broke before there was an answer.", again=True),
        "auth_error": Trouble(_WENT, "The key was not accepted. Look at it in Settings, under Claude."),
        "workspace_missing": Trouble(
            _WENT, "The key is for a whole organization. Make one for a single workspace."
        ),
        "retention_too_short": Trouble(
            _WENT,
            "This model is only for accounts that let what is sent be kept for 30 days, and yours"
            " does not.",
        ),
        "account_limit": Trouble(
            _WENT, "The account behind the key has no money left, or has reached a limit of its own."
        ),
        "model_unavailable": Trouble(_WENT, "This key gives no access to the model Cortex asks."),
        "bad_request": Trouble(_WENT, "The other side did not take it."),
        "busy": Trouble(_WENT, "There is too much to do on the other side just now.", again=True),
        "server_error": Trouble(_WENT, "Something went wrong on the other side.", again=True),
        "refusal": Trouble(_WENT, "Claude did not want to answer this."),
        "max_tokens_truncated": Trouble(_WENT, "The answer broke off in the middle."),
        "invalid_response": Trouble(_WENT, "Nobody can read what came back.", again=True),
        "unusable": Trouble(_WENT, "What came back could not be used."),
        "no_step": Trouble(_WENT, "Claude knows nothing that would help more."),
        # Nobody knows from the reason alone whether it was before or afterwards.
        "broken_off": Trouble(_WHO_KNOWS, "It was broken off.", again=True),
        "out_of_time": Trouble(_WHO_KNOWS, "It took longer than Cortex waits.", again=True),
        "failed": Trouble(_WHO_KNOWS, "Something went wrong in Cortex itself.", again=True),
    }
)
"""By the reasons that ``cortex/services/llm_engine/client.py`` explains, and two of ``Asking``."""


def what_happened(reason: str, went: bool | None = None) -> Trouble:
    """There is no answer from Claude. ``went``: whether a request had left this Mac."""

    known = _TROUBLES.get(reason, _TROUBLES["failed"])
    generic = known.title in (_STAYED, _WENT, _WHO_KNOWS)
    if went is None or not generic:
        return known
    return replace(known, title=_WENT if went else _STAYED)


# -- without being shown ------------------------------------------------------


def tell_ahead(given: Standing, now: int, calendar: Calendar) -> str:
    """What somebody has said "Go ahead" to, for as long as it holds."""

    code = "with" if given.code else "without"
    return f"You said so {calendar.which_day(given.given_at, now)}, to an example {code} the code."


@dataclass(frozen=True, slots=True)
class Over:
    """Somebody had said that Claude may go ahead, and it ended without them."""

    why: str
    """As :func:`~cortex.services.llm_engine.standing.holds_for` says it."""
    was_for: str
    """Who was to get the requests, and for how many days they keep one."""
    was_kept: int
    instead: str
    """Who would get them now."""
    kept: int


def why_over(over: Over) -> str:
    """Why each request is shown first again."""

    match over.why:
        case "with_the_code":
            return "“Go ahead” was for requests without the code in sight. Read an example with it."
        case "another_receiver":
            before, now = (whose.partition(", ")[0] for whose in (over.was_for, over.instead))
            if before == now:
                # Only the part of the world is another one.
                before, now = over.was_for, over.instead
            return f"“Go ahead” was for {before}. It ended when you chose {now}."
        case "kept_longer":
            whose = over.was_for.partition(", ")[0]
            before = f"keeps for up to {over.was_kept} days" if over.was_kept else "does not keep"
            return (
                f"“Go ahead” was for requests that {whose} {before}. It would keep these for up to"
                f" {over.kept} days."
            )
    return "What may go to Claude has changed since you said “Go ahead”. Read an example again."


# -- what has gone ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Fate:
    """What became of the suggestion that a request was about."""

    by_claude: bool
    """Its words were on the card. Otherwise those of Cortex came instead."""
    became: str | None
    """As ``Helpfulness`` says it. ``None``: nobody has decided anything."""
    open: bool = False


_BECAME: Final[Mapping[str, str]] = {
    "kept": "You opened it.", "taken_up": "You opened it.",
    "undone": "You opened it, and took it back.", "failed": "You opened it, and that did not work.",
    "turned_down": "You passed over it.", "run_out": "You passed over it.",
}


def tell_went(
    went: Sequence[Went], fate: Callable[[str], Fate | None], now: int, calendar: Calendar
) -> WentView:
    if not went:
        return WentView(title="Nothing went in the last seven days.")
    whom = {_whom(one) for one in went}
    same, micros = len(whom) == 1, sum(one.micros for one in went)
    if any(one.at_most for one in went):
        price = f"for {_cents(micros / MICROS)} at most"
    else:
        price = f"for {_cents(micros / MICROS) if micros >= MICROS / 100 else 'less than a cent'} in all"
    return WentView(
        title=sentence(f"{count(len(went), 'request')} in the last seven days"),
        text=sentence(f"{min(whom) if same else 'To Claude'}, {price}"),
        rows=tuple(_row(one, fate(one.name), now, calendar, alike=same) for one in went),
    )


def withheld() -> WentView:
    return WentView(title=LOOKED_ON[0], text="What went to Claude is hidden meanwhile.")


_WHERE: Final = re.compile(r".+?, line \d+(?= \(|: )")
"""So the second line of a request begins if it is about an error. Most of them have the same first
line, and somebody wants to know which is which."""


def _whom(went: Went) -> str:
    return f"To {went.question.model} at {went.question.receiver}"


def _row(went: Went, fate: Fate | None, now: int, calendar: Calendar, *, alike: bool) -> WentRow:
    question, day = went.question, calendar.which_day(went.at, now)
    title, _, rest = question.words.partition("\n")
    where = _WHERE.match(rest)
    line = (
        f"{where[0]}." if where else "", f"{day[0].upper()}{day[1:]} at {calendar.clock(went.at)}.",
        _what_became(went, fate), "" if alike else f"{_whom(went)}.",
    )  # fmt: skip
    return WentRow(
        id=went.name, title=title,
        line=" ".join(part for part in line if part), words=question.words,
        came=f"{'You had read it.' if question.read else 'You had not read it.'} {_what_came(went)}",
        reply=went.answer,
    )  # fmt: skip


def _what_became(went: Went, fate: Fate | None) -> str:
    if went.came in ("", UNKNOWN):
        return "It may have gone." if went.came else "It is on its way."
    if fate is None:
        return "It was over before anything could be shown." if went.came == ANSWERED else ""
    if not fate.by_claude:
        return "Cortex’s own step came instead."
    if fate.open and fate.became is None:
        return "It is on the card."
    return _BECAME.get(fate.became or "", "It was gone before you had decided.")


def _what_came(went: Went) -> str:
    if went.came == ANSWERED:
        return f"This came back, for {_price(went)}:"
    if went.came == LATE:
        return f"The answer came too late, for {_price(went)}, and was thrown away."
    if went.came == UNKNOWN:
        return "It may have gone: Cortex ended before anybody could tell."
    if not went.came:
        return "Nothing has come back yet."
    trouble = what_happened(went.came, True).text
    return f"{trouble} This came back, for {_price(went)}:" if went.answer else trouble


def _price(went: Went) -> str:
    """What it was, or the most that it can have been."""

    if went.at_most:
        return f"{_cents(went.micros / MICROS)} at most"
    cents = round(went.micros / MICROS * 100)
    return f"about {count(cents, 'cent')}" if cents else "less than one cent"


def _cents(dollars: float) -> str:
    """Rounded up. No request costs a dollar."""

    return count(max(1, ceil(round(dollars * 100, 6))), "cent")


__all__ = [
    "Fate", "Over", "Request", "Seen", "Trouble", "keeps", "reads", "tell_ahead", "tell_request",
    "tell_went", "what_happened", "why_over", "withheld",
]  # fmt: skip
