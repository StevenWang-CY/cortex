"""A request to Claude in words: what would go, what came of it, and what has gone.

Of a request that somebody has sent there are three things to say when no answer comes: it did not
go, it went, or nobody can tell. They are never mixed up. Whoever asks Claude says with every
reason which of them it was.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import ceil
from types import MappingProxyType
from typing import Final, Literal
from urllib.parse import urlsplit

from cortex.libs.ports.spending import MICROS, Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Went
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.libs.schemas.privacy import ContextPreviewResponse, Standing
from cortex.libs.schemas.views import KindView, ReplyView, RequestView, WentRow, WentView
from cortex.services.llm_engine.catalogue import CONTEXT_FIELD_CATALOG
from cortex.services.presentation.words import LOOKED_ON, MINUTE_MS, Calendar, count, sentence

LAST_SECONDS_MS: Final = 10_000


@dataclass(frozen=True, slots=True)
class Kind:
    """One kind of thing that may go along, and what exactly that is."""

    id: str
    name: str
    help: str


NOTICED: Final = "noticed"
"""Without it there is nothing to ask Claude about."""
KINDS: Final = (
    Kind(
        NOTICED, "What Cortex noticed",
        "The words on the card: what happened, and why it speaks of it.",
    ),
    Kind("user_goal", "Your goal", "In your own words."),
    Kind(
        "editor_metadata", "Where you are in a file",
        "The name of the file, without its folder, that of the function, and the numbers of the"
        " lines with errors.",
    ),
    Kind(
        "editor_content", "Code and errors",
        "The code in sight, at most 3,000 letters of it, and up to three errors.",
    ),
    Kind(
        "browser_metadata", "Open tabs",
        "Title, site and kind of at most thirty, which one is in front, and what you have searched"
        " for. Never the whole address.",
    ),
    Kind(
        "workspace_aggregates", "What is in front",
        "Only whether that is the editor, the browser or another program.",
    ),
)
"""In the order in which they help Claude. All are off until somebody chooses them."""
NOTE: Final = "extra_context"
"""The seventh kind has no switch of its own: it goes if there is a note."""


# -- one request --------------------------------------------------------------

Stands = Literal["preparing", "shown", "sending", "answered", "failed", "nothing", "gone"]


@dataclass(frozen=True, slots=True)
class Request:
    """Everything that is known about one request."""

    stands: Stands
    """``shown``: somebody can read it. Whether it can still be sent is a matter of the time."""
    name: str = field(default="", repr=False)
    """Whoever has it can send the request, once."""
    about: str = ""
    """The suggestion it is about."""
    example: bool = False
    seen: ContextPreviewResponse | None = field(default=None, repr=False)
    room: Verdict = Verdict(True)
    """Whether the most that it can cost can be paid now, and why not."""
    plan: InterventionPlan | None = field(default=None, repr=False)
    """What came back. It is here if the card could not take it."""
    why: str = ""
    """In a word, as ``PlannerError`` says it, why there is nothing to read or no answer."""
    went: bool | None = None
    """Whether anything had left this Mac by then. ``None``: nobody knows."""


def tell_request(request: Request, now: int, *, rev: int, watched: bool = False) -> RequestView:
    """Compose the document for this moment. While others can see the screen, as ``watched`` says,
    there is not a word in it of what is somebody's own business."""

    view = RequestView(
        rev=rev, id=request.name, about=request.about, example=request.example, phase="gone", title=""
    )
    told = _tell(view, request, now)
    if watched and (told.words or told.reply is not None):
        title, text = LOOKED_ON
        return view.model_copy(update={"phase": told.phase, "title": title, "text": text})
    return told


def _tell(view: RequestView, request: Request, now: int) -> RequestView:
    match request.stands:
        case "gone":
            return view
        case "preparing":
            text = "Cortex puts together what Claude would get. Nothing goes yet."
            return view.model_copy(update={"phase": "preparing", "title": "One moment.", "text": text})
        case "nothing":
            text, again = _BEFOREHAND.get(request.why, (_NO_ANSWER, True))
            return view.model_copy(update={
                "phase": "nothing", "title": "There is nothing to read.", "text": text,
                "again": _ANEW if again else "",
            })  # fmt: skip
        case "failed":
            trouble = what_happened(request.why, request.went)
            return _with_the_words(view, request).model_copy(update={
                "phase": "failed", "title": trouble.title, "text": f"{trouble.text} {_USED_UP}",
                "again": _ANEW if trouble.again else "",
            })  # fmt: skip
        case "answered":
            return _answered(view, request)
        case "sending":
            whole = _with_the_words(view, request)
            title, text = "This is on its way to Claude.", _where_it_goes(request, going=True)
            return whole.model_copy(update={"phase": "sending", "title": title, "text": text})
    return _shown(view, request, now)


def changes_at(request: Request, now: int) -> int | None:
    """When the document says something else although nothing has happened, if it ever will."""

    if request.stands != "shown" or request.seen is None:
        return None
    until = request.seen.expires_at_unix_ms
    moments = (until - MINUTE_MS, until - LAST_SECONDS_MS, until)
    return next((moment for moment in moments if moment > now), None)


def _shown(view: RequestView, request: Request, now: int) -> RequestView:
    seen = request.seen
    assert seen is not None
    whole, left = _with_the_words(view, request), seen.expires_at_unix_ms - now
    title, text = "This is what Claude would get.", _where_it_goes(request, going=False)
    if request.example:
        title, text = "Claude would get such things, unread.", _to_go_ahead(seen)
    said = whole.model_copy(update={"phase": "shown", "title": title, "text": text})
    if left <= 0:
        return said.model_copy(update={
            "phase": "over", "again": _ANEW, "until": None,
            "note": "Its time is over." if request.example else "Its time is over. Nothing was sent.",
        })  # fmt: skip
    if not request.room.may and not request.example:
        note = _NOBODY_CAN_TELL if request.room.why == "out of touch" else _NO_ROOM
        return said.model_copy(update={"until": None, "note": note})
    if not whole.kinds:
        return said.model_copy(update={"until": None, "note": _NOTHING_CHOSEN})
    doing = "say so" if request.example else "send it"
    note = f"{'Each' if request.example else 'It'} can cost {_cents(seen.costs_at_most_usd or 0)} at most."
    if left <= LAST_SECONDS_MS:
        note = f"A few seconds are left to {doing}."
    elif left <= MINUTE_MS:
        note = f"Less than a minute is left to {doing}."
    return said.model_copy(update={"send": "Go ahead" if request.example else "Send it once", "note": note})


def _with_the_words(view: RequestView, request: Request) -> RequestView:
    seen = request.seen
    if seen is None:
        return view
    kinds = _became(seen, example=request.example)
    return view.model_copy(update={
        "words": seen.outbound_user_prompt, "same": seen.same_words_as_before, "kinds": kinds,
        "along": _along(seen, kinds, example=request.example),
        "keeps": seen.retention.summary, "rules": str(seen.retention.documentation_url),
        "until": seen.expires_at_unix_ms,
    })  # fmt: skip


def _where_it_goes(request: Request, *, going: bool) -> str:
    seen = request.seen
    if seen is None:
        return ""
    whole = "Every word about you and your work"
    with_it = "Only Cortex’s own instructions go with it, the same for everybody"
    receiver, model = seen.retention.destination, seen.model
    if going:
        return f"{whole}. {with_it}. It goes to {receiver}, and {model} reads it."
    return (
        f"{whole}, and nothing has gone yet. {with_it}. It would go to {receiver}, and {model} would"
        " read it."
    )


def _to_go_ahead(seen: ContextPreviewResponse) -> str:
    return (
        "This is an example, made of what is open now, and it does not go. After “Go ahead” one like"
        f" it goes to {seen.retention.destination} for each suggestion, before you see it, with the same"
        " kinds of things in it. Nothing goes if anything in it looks like a secret, while others can"
        " see this screen, or while Cortex is paused."
    )


def _answered(view: RequestView, request: Request) -> RequestView:
    late = "The suggestion it was about is over by now. " if request.about else ""
    return view.model_copy(update={
        "phase": "answered", "title": "Claude has answered.",
        "text": f"{late}This is what came back. Nothing on this Mac was changed by it.",
        "reply": reply_in(request.plan) if request.plan is not None else None,
    })  # fmt: skip


def kind_of(field_path: str) -> str:
    """Which kind a field of a request belongs to."""

    field = CONTEXT_FIELD_CATALOG.get(field_path)
    return (field.selection_key or "") if field else ""


def _became(seen: ContextPreviewResponse, *, example: bool) -> tuple[KindView, ...]:
    found = []
    for name, id in (*((kind.name, kind.id) for kind in KINDS), ("Your note", NOTE)):
        if not getattr(seen.selection, id):
            continue
        fields = [one for one in seen.field_disclosures if kind_of(one.field_path) == id]
        taken = sum(one.redaction_count for one in fields)
        note = ""
        if all(one.disposition == "omitted" for one in fields):
            note = _NOTHING_NOW
        elif taken:
            note = _taken_out(taken, example=example)
        found.append(KindView(id=id, name=name, note=note))
    return tuple(found)


def _along(seen: ContextPreviewResponse, kinds: Sequence[KindView], *, example: bool) -> str:
    """All of that in a line or two, for whoever has the list folded up."""

    def names(there: bool) -> str:
        return ", ".join(
            _inside(kind.name) for kind in kinds if (kind.note != _NOTHING_NOW) is there
        )

    taken = _taken_out(seen.redaction_count, example=example) if seen.redaction_count else ""
    missing = f"There is nothing now of {names(False)}" if names(False) else ""
    return " ".join(sentence(part) for part in (names(True) or "Nothing yet", taken, missing) if part)


_NOTHING_NOW: Final = "There is nothing now"


def _inside(name: str) -> str:
    """In the middle of a sentence."""

    return f"{name[0].lower()}{name[1:]}"


def _taken_out(secrets: int, *, example: bool) -> str:
    """An example is about what would go unread, and nothing goes unread that had one in it."""

    if example:
        there = "is one secret" if secrets == 1 else f"are {count(secrets, 'secret')}"
        return f"There {there} in it, so a request like this would stay here"
    return f"{sentence(count(secrets, 'secret'))[:-1]} {'was' if secrets == 1 else 'were'} taken out"


# -- what came back -----------------------------------------------------------


def reply_in(plan: InterventionPlan) -> ReplyView:
    first = plan.suggested_actions[0] if plan.suggested_actions else None
    said = ReplyView(headline=plan.headline, summary=plan.situation_summary, step=plan.primary_focus)
    if first is None:
        return said
    opens = first.action_type == "open_url" and proves_whose_it_is(first.target)
    return said.model_copy(update={
        "step": first.label, "where": _where(first), "address": first.target if opens else "",
    })  # fmt: skip


def proves_whose_it_is(address: str) -> bool:
    """Whether what opens there comes from whom the address names."""

    try:
        at = urlsplit(address)
        return at.scheme == "https" and bool(at.hostname) and "@" not in at.netloc
    except ValueError:
        return False


def _where(action: SuggestedAction) -> str:
    """An address by its real name, whatever Claude calls it. Of the others, which program."""

    if action.action_type == "open_url":
        return urlsplit(action.target).hostname or "" if proves_whose_it_is(action.target) else ""
    return {
        "search_error": "a search", "highlight_tab": "a tab", "resume_last_active_file": "the editor",
    }.get(action.action_type, "")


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
_USED_UP: Final = "Each request can be sent once, so this one is used up."
_ANEW: Final = "Show it anew"

_OFF: Final = "Claude is switched off."
_NO_KEY: Final = "Claude needs a key or a sign-in first."
_LOCKED: Final = "The Keychain does not say whether there is a key. Unlock it first."
_NO_PROJECT: Final = "Google asks which project pays, and this Mac names none."
_NO_ROOM: Final = "There is no room for it below your limit for 24 hours."
_NOBODY_CAN_TELL: Final = (
    "Your other Macs can’t be reached, so Cortex can’t tell what is left of the limit."
)
_NOTHING_CHOSEN: Final = "Choose what may go along."
_NO_ACCOUNT: Final = "Cortex can’t tell what was spent so far, so it spends nothing."
_NOT_READY: Final = Trouble(_STAYED, "It was no longer ready to be sent.", again=True)

_AFTERWARDS: Final[Mapping[str, Trouble]] = MappingProxyType(
    {
        # Before anything has left this Mac.
        "claude_is_off": Trouble(_STAYED, _OFF),
        "external_context_disabled": Trouble(_STAYED, _OFF),
        "credentials_missing": Trouble(_STAYED, _NO_KEY),
        "keychain_silent": Trouble(_STAYED, _LOCKED),
        "project_missing": Trouble(_STAYED, _NO_PROJECT),
        "context_preview_missing_or_replayed": _NOT_READY,
        "context_preview_confirmation_invalid": _NOT_READY,
        "context_preview_expired": Trouble(_STAYED, "Its time was over.", again=True),
        "budget_reached": Trouble(_STAYED, _NO_ROOM),
        "budget_unaccountable": Trouble(_STAYED, _NO_ACCOUNT),
        "not_written_down": Trouble(
            _STAYED, "Cortex can’t write down what goes, so nothing does. The disk may be full."
        ),
        "no_connection": Trouble(
            _STAYED, "The other side could not be reached. This Mac may be offline.", again=True
        ),
        # Afterwards.
        "no_answer": Trouble(_WENT, "The connection broke before there was an answer.", again=True),
        "auth_error": Trouble(
            _WENT, "The key was not accepted. Look at it in Settings, under Claude."
        ),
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
        "bad_request": Trouble(_WENT, "It was turned away as it was."),
        "context_window_exceeded": Trouble(
            _WENT, "It was too long for Claude. Leave something out."
        ),
        "busy": Trouble(_WENT, "There is too much to do on the other side just now.", again=True),
        "server_error": Trouble(_WENT, "Something went wrong on the other side.", again=True),
        "refusal": Trouble(_WENT, "Claude did not want to answer this."),
        "max_tokens_truncated": Trouble(_WENT, "The answer broke off in the middle."),
        "invalid_response": Trouble(
            _WENT, "It came back unreadable, and nothing was done with it.", again=True
        ),
        "no_step": Trouble(_WENT, "Claude knows nothing that would help here."),
        # Nobody knows from the reason alone whether it was before or afterwards.
        "broken_off": Trouble(_WHO_KNOWS, "It was broken off.", again=True),
        "out_of_time": Trouble(_WHO_KNOWS, "It took longer than Cortex waits.", again=True),
        "failed": Trouble(_WHO_KNOWS, "Something went wrong in Cortex itself.", again=True),
    }
)
"""By the reasons that ``cortex/services/llm_engine/client.py`` explains."""


def what_happened(reason: str, went: bool | None = None) -> Trouble:
    """There is no answer from Claude. ``went``: whether a request had left this Mac."""

    known = _AFTERWARDS.get(reason, Trouble(_WHO_KNOWS, "There was no answer.", again=True))
    return known if went is None else replace(known, title=_WENT if went else _STAYED)


_NO_ANSWER: Final = "Something went wrong here. Try again in a moment."
_BEFOREHAND: Final[Mapping[str, tuple[str, bool]]] = MappingProxyType(
    {
        "claude_is_off": (_OFF, False),
        "external_context_disabled": (_OFF, False),
        "credentials_missing": (_NO_KEY, False),
        "keychain_silent": (_LOCKED, True),
        "project_missing": (_NO_PROJECT, False),
        "paused": ("Cortex is paused, so it does not know what is in front of you.", True),
        "too_long": ("That would be more than Cortex sends at once. Leave something out.", False),
        "suggestion_over": ("The suggestion is over by now.", False),
    }
)  # fmt: skip
"""Why Cortex has made none, and whether it may be another matter a moment later."""


# -- without being shown ------------------------------------------------------


def tell_ahead(given: Standing, now: int, calendar: Calendar) -> str:
    """What somebody has said "Go ahead" to, for as long as it holds."""

    chosen = ", ".join(_inside(kind.name) for kind in KINDS if getattr(given.kinds, kind.id))
    said = f"You said so {calendar.which_day(given.given_at, now)}."
    return f"{said} To {given.receiver} may go: {chosen}."


def why_over(why: str, was_for: str, instead: str) -> str:
    """Somebody had said "Go ahead", and each request is shown first again."""

    if why == "other_terms":
        return "What may go to Claude has changed since you said “Go ahead”. Read an example again."
    return f"“Go ahead” was for {was_for}. It ended when {instead} took its place."


# -- what has gone ------------------------------------------------------------

_ABOUT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "same error": "The same error", "hard problem": "A hard problem",
        "adrift": "Somewhere else", "scattered": "Many pages", "": "A question of yours",
    }
)  # fmt: skip
"""By the names of the rules that notice something."""


def tell_went(went: Sequence[Went], now: int, calendar: Calendar) -> WentView:
    return WentView(rows=tuple(_row(one, now, calendar) for one in went))


def withheld() -> WentView:
    return WentView(withheld=True)


def _row(went: Went, now: int, calendar: Calendar) -> WentRow:
    question, day = went.question, calendar.which_day(went.at, now)
    how = "You had read it." if question.read else "You had not read it."
    return WentRow(
        id=went.id, title=_ABOUT.get(question.rule, "Something that Cortex noticed"),
        when=f"{day[0].upper()}{day[1:]} at {calendar.clock(went.at)}",
        line=f"To {question.model} at {question.receiver}, for {_price(went)}. {how}",
        words=question.words, came=_what_came(went), reply=went.answer,
    )  # fmt: skip


def _what_came(went: Went) -> str:
    said = {
        "": "It is on its way.",
        UNKNOWN: "It may have gone. Cortex ended before anybody could tell.",
        ANSWERED: "This came back:",
        LATE: "The answer came too late, and was thrown away.",
    }.get(went.came)
    if said is not None:
        return said
    trouble = what_happened(went.came, True).text
    return f"{trouble} This came back:" if went.answer else trouble


def _price(went: Went) -> str:
    """What it was, or the most that it can have been."""

    if went.at_most:
        return f"{_cents(went.micros / MICROS)} at most"
    if not went.micros:
        return "nothing"
    cents = round(went.micros / MICROS * 100)
    return f"about {count(cents, 'cent')}" if cents else "less than one cent"


def _cents(dollars: float) -> str:
    """Rounded up. No request costs a dollar."""

    return count(max(1, ceil(round(dollars * 100, 6))), "cent")


__all__ = [
    "KINDS", "NOTE", "NOTICED", "Kind", "Request", "Trouble", "changes_at",
    "kind_of", "proves_whose_it_is", "reply_in", "tell_ahead", "tell_request", "tell_went",
    "what_happened", "why_over", "withheld",
]  # fmt: skip
