"""A request to Claude in words: what would go, whether it went, and what is said about it later."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC
from typing import Any

import pytest

from cortex.libs.config.settings import ProviderId
from cortex.libs.ports.spending import Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Question, Went
from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.libs.schemas.views import RequestView
from cortex.scripts.request_contracts import CHOSEN, NOTICED, PLAN, prepared
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.catalogue import CONTEXT_FIELD_CATALOG
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.client import (
    TRANSPORT_CREDENTIALS_MISSING,
    TRANSPORT_DISABLED,
    TRANSPORT_KEYCHAIN_SILENT,
    TRANSPORT_PROJECT_MISSING,
)
from cortex.services.llm_engine.plan_draft import STOPPED
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import (
    KINDS,
    NOTE,
    Request,
    changes_at,
    kind_of,
    proves_whose_it_is,
    reply_in,
    tell_ahead,
    tell_request,
    tell_went,
    what_happened,
    why_over,
    withheld,
)
from cortex.services.presentation.words import Calendar
from cortex.tests.support.claude import NEVER, Desk, Reply, Server, message, refused, text

NOW = 1_797_949_680_000
WENT, STAYED, WHO_KNOWS = (
    "It went, and nothing came of it.",
    "It did not go.",
    "Cortex can’t tell if it went.",
)


def shown(seconds: float = 600, **how: Any) -> Request:
    return Request("shown", f"ctx_{'a' * 43}", seen=prepared(NOW, seconds=seconds, **how))


def told(request: Request, now: int = NOW, **how: Any) -> RequestView:
    return tell_request(request, now, rev=1, **how)


# -- what may go ------------------------------------------------------------


def test_every_kind_that_cortex_knows_is_offered_and_every_field_has_one() -> None:
    offered = {kind.id for kind in KINDS} | {NOTE}
    assert offered == set(ContextSourceSelection.model_fields)
    for path, policy in CONTEXT_FIELD_CATALOG.items():
        if policy.selection_key is not None:
            assert kind_of(path) == policy.selection_key, path
    assert kind_of("something newer") == ""


def test_no_more_goes_than_the_page_says() -> None:
    """Somebody chooses by these sentences, so each of them has to hold for what Cortex does."""

    says = {kind.id: kind.help for kind in KINDS}
    file = EditorContext(
        file_path="/somebody/secret project/parser.py", visible_range=(1, 400),
        symbol_at_cursor="parse",
        diagnostics=[
            Diagnostic(severity=severity, message=f"{severity} {n}", line=n, column=7, code="E1")
            for n in range(1, 6) for severity in ("error", "warning")
        ],
        visible_code="ж" * 5_000,
    )  # fmt: skip
    tabs = [
        TabInfo(
            title=f"Page {n}", url=f"https://site{n}.example/a/path?with=more", tab_type="reference",
            topic_hint=f"what was searched {n}", is_active=n == 3,
        )
        for n in range(40)
    ]  # fmt: skip
    context = TaskContext(
        active_app="vscode", goal="the parser", editor_context=file,
        browser_context=BrowserContext(active_tab_title="", active_tab_url="", all_tabs=tabs),
    )  # fmt: skip

    def goes(*kinds: str) -> str:
        chosen = ContextSourceSelection.model_validate(
            {kind.id: kind.id in kinds for kind in KINDS}
        )
        return clean(context, chosen, facts=NOTICED).outbound.words

    code = goes("editor_content")
    assert code.count("ж") == 3_000 and "at most 3,000 letters" in says["editor_content"]
    assert len(re.findall(r"error \d", code)) == 3 and "up to three errors" in says["editor_content"]
    assert "warning" not in code and "parser.py" not in code and "parse\n" not in code

    names, says_so = goes("editor_metadata"), says["editor_metadata"]
    assert "File: parser.py" in names and "In: parse" in names and "without its folder" in says_so
    assert "secret project" not in names and "ж" not in names and "error" not in names
    assert "in line 1:" in goes("editor_metadata", "editor_content") and "line" in says_so

    open_tabs, about_them = goes("browser_metadata"), says["browser_metadata"]
    assert open_tabs.count("https://site") == 30 and "at most thirty" in about_them
    assert "what was searched" in open_tabs and "searched for" in about_them
    assert "[reference]: Page 2" in open_tabs and "kind" in about_them
    assert "[reference, in front]: Page 3" in open_tabs and "which one is in front" in about_them
    assert "path" not in open_tabs and "never the whole address" in about_them.lower()

    front = goes("workspace_aggregates")
    assert "In front: the editor" in front and "parser" not in front
    assert says["workspace_aggregates"].startswith("Only whether")

    noticed = goes("noticed")
    for words in (NOTICED.headline, NOTICED.summary, *NOTICED.reasons):
        assert words in noticed and words not in front
    assert says["noticed"] == "The words on the card: what happened, and why it speaks of it."


# -- one request ------------------------------------------------------------


def test_every_word_is_shown_as_it_would_go() -> None:
    odd = "\n\n   three spaces, a tab\t, <b>no markup</b>, 中文  \n"
    request = shown(code=odd)
    assert request.seen is not None and odd in request.seen.outbound_user_prompt
    for stands in ("shown", "sending", "failed"):
        view = told(replace(request, stands=stands))
        assert view.words == request.seen.outbound_user_prompt and not view.same
    again = request.seen.model_copy(update={"same_words_as_before": True})
    assert told(replace(request, seen=again)).same


def test_it_says_what_became_of_everything_that_was_chosen() -> None:
    view = told(shown(code=f"token = \"{'x1y2' * 6}\""))
    assert {kind.name: kind.note for kind in view.kinds} == {
        "What Cortex noticed": "", "Your goal": "", "Where you are in a file": "",
        "Code and errors": "One secret was taken out", "Open tabs": "",
    }  # fmt: skip
    assert view.along == (
        "What Cortex noticed, your goal, where you are in a file, code and errors, open tabs."
        " One secret was taken out."
    )
    missing = shown(kinds=("noticed", "user_goal", "editor_content"))
    assert missing.seen is not None
    gone = [
        one.model_copy(update={"disposition": "omitted"}) if one.field_path == "goal" else one
        for one in missing.seen.field_disclosures
    ]
    seen = missing.seen.model_copy(update={"field_disclosures": gone})
    view = told(replace(missing, seen=seen))
    assert [kind.note for kind in view.kinds] == ["", "There is nothing now", ""]
    assert view.along == (
        "What Cortex noticed, code and errors. There is nothing now of your goal."
    )


@pytest.mark.parametrize(
    ("through", "receiver"),
    [
        ("direct", "Anthropic"),
        ("bedrock", "Amazon Bedrock, in the United States"),
        ("vertex", "Google Vertex AI, wherever there is room"),
    ],
)
def test_it_names_who_would_get_it_and_that_nothing_has_gone(
    through: ProviderId, receiver: str
) -> None:
    request = shown(through=through)
    before = told(request)
    assert before.title == "This is what Claude would get." and "nothing has gone yet" in before.text
    assert before.text.endswith(f"It would go to {receiver}, and Claude Sonnet 5.6 would read it.")
    assert "Cortex’s own instructions" in before.text, "they go as well, and are not among the words"
    going = told(replace(request, stands="sending"))
    assert going.title == "This is on its way to Claude." and "nothing has gone" not in going.text
    assert going.text.endswith(f"It goes to {receiver}, and Claude Sonnet 5.6 reads it.")
    example = told(replace(request, example=True))
    assert f"goes to {receiver} for each suggestion, before you see it" in example.text


def test_an_example_says_what_somebody_agrees_to_and_a_secret_in_it_that_it_would_stay() -> None:
    """Whatever is said there is decided in ``llm_engine/standing.py``, and tested with that."""

    view = told(replace(shown(), example=True))
    assert view.title == "Claude would get such things, unread." and view.send == "Go ahead"
    for words in (
        "it does not go", "with the same kinds of things in it", "looks like a secret",
        "while others can see this screen", "while Cortex is paused",
    ):  # fmt: skip
        assert words in view.text
    with_one = told(replace(shown(code=f"token = \"{'x1y2' * 6}\""), example=True))
    assert "There is one secret in it, so a request like this would stay here." in with_one.along
    assert "taken out" not in with_one.along and with_one.send == "Go ahead"


@pytest.mark.parametrize(
    ("left", "note", "until"),
    [
        (600_000, "It can cost five cents at most.", 60_000),
        (60_001, "It can cost five cents at most.", 60_000),
        (60_000, "Less than a minute is left to send it.", 10_000),
        (10_001, "Less than a minute is left to send it.", 10_000),
        (10_000, "A few seconds are left to send it.", 0),
        (1, "A few seconds are left to send it.", 0),
    ],
)
def test_nobody_is_hurried_before_the_last_minute(left: int, note: str, until: int) -> None:
    """And no seconds are counted: a sentence stands for as long as it is true."""

    request = shown(seconds=left / 1000)
    view = told(request)
    assert (view.phase, view.send, view.note) == ("shown", "Send it once", note)
    assert view.until == NOW + left and changes_at(request, NOW) == NOW + left - until


def test_when_its_time_is_over_it_can_be_read_and_made_anew() -> None:
    for request, note in (
        (shown(seconds=0), "Its time is over. Nothing was sent."),
        (replace(shown(seconds=-60), example=True), "Its time is over."),
    ):
        view = told(request)
        assert (view.phase, view.send, view.again) == ("over", "", "Show it anew")
        assert view.note == note and view.words and changes_at(request, NOW) is None


@pytest.mark.parametrize(
    ("dollars", "says"), [(0.0491, "five cents"), (0.05, "five cents"), (0.0501, "six cents"), (0.0002, "one cent")]
)
def test_it_never_costs_more_than_it_says(dollars: float, says: str) -> None:
    request = shown()
    assert request.seen is not None
    seen = request.seen.model_copy(update={"costs_at_most_usd": dollars})
    assert told(replace(request, seen=seen)).note == f"It can cost {says} at most."
    assert told(replace(request, seen=seen, example=True)).note == f"Each can cost {says} at most."


def test_without_room_or_without_anything_chosen_there_is_no_button() -> None:
    no_room = told(replace(shown(), room=Verdict(False, "enough")))
    assert no_room.send == "" and no_room.note == (
        "There is no room for it below your limit for 24 hours."
    )
    assert told(replace(shown(), room=Verdict(False, "enough"), example=True)).send, "for later ones"
    alone = told(replace(shown(), room=Verdict(False, "out of touch")))
    assert (alone.send, alone.note) == (
        "", "Your other Macs can’t be reached, so Cortex can’t tell what is left of the limit.",
    )  # fmt: skip
    nothing = told(shown(kinds=()))
    assert (nothing.send, nothing.note) == ("", "Choose what may go along.")
    assert nothing.along == "Nothing yet." and nothing.kinds == ()


@pytest.mark.parametrize("stands", ["shown", "sending", "failed", "answered"])
def test_while_others_look_on_there_is_nothing_of_it(stands: Any) -> None:
    view = told(replace(shown(), stands=stands, plan=PLAN), watched=True)
    assert view.title == "Others may see this screen." and view.phase == stands
    empty = view.model_dump(exclude={"rev", "id", "phase", "title", "text"})
    assert not any(empty.values()), empty


# -- whether it went --------------------------------------------------------


@pytest.mark.parametrize(
    ("replies", "dollars", "title"),
    [
        ([Reply(message(text("not json")))] * 2, 20, WENT),
        ([Reply(message(stopped="refusal"))], 20, WENT),
        ([Reply(message(stopped="max_tokens"))], 20, WENT),
        ([Reply(message(stopped="model_context_window_exceeded"))], 20, WENT),
        ([Reply(refused("authentication_error"), 401)], 20, WENT),
        ([Reply(refused("not_found_error"), 404)], 20, WENT),
        ([Reply(refused("invalid_request_error"), 400)], 20, WENT),
        ([Reply(refused("rate_limit_error"), 429)] * 2, 20, WENT),
        ([Reply(refused("billing_error"), 402)], 20, WENT),
        ([Reply(refused("api_error"), 500)] * 2, 20, WENT),
        ([Reply(cut=True)] * 2, 20, WENT),
        ([], 0, STAYED),
    ],
)
async def test_what_is_said_holds_for_what_the_planner_has_done(
    monkeypatch: pytest.MonkeyPatch, replies: list[Reply], dollars: float, title: str
) -> None:
    """This is the real one, with its attempts and its account, and a provider that is played."""

    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.0, 0.0))
    async with Server(*replies) as provider:
        error = await Desk(monkeypatch, provider, dollars=dollars).fails()
        left = len(provider.seen)
    assert left == len(replies)
    assert what_happened(error.reason, error.went).title == title
    from_the_reason_alone = what_happened(error.reason)
    assert from_the_reason_alone.title == title
    unknown = what_happened("something newer")
    assert from_the_reason_alone.text != unknown.text, "it has words of its own"
    view = told(replace(shown(), stands="failed", why=error.reason, went=error.went))
    assert view.title == title and view.send == "" and view.words


async def test_one_that_took_too_long_may_have_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    async with Server(NEVER) as provider:
        error = await Desk(monkeypatch, provider).fails(within=0.5)
        assert len(provider.seen) == 1
    assert what_happened(error.reason).title == WHO_KNOWS
    assert what_happened(error.reason, error.went).title == WENT


async def test_one_that_reached_nobody_did_not_go(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.0, 0.0))
    async with Server() as provider:
        desk = Desk(monkeypatch, provider)
    error = await desk.fails()
    assert what_happened(error.reason).title == STAYED
    assert what_happened(error.reason, error.went).title == STAYED


def test_if_the_planner_says_whether_it_went_that_is_what_holds() -> None:
    for reason in ("budget_reached", "out_of_time", "invalid_response", "something newer", ""):
        assert what_happened(reason, went=True).title == WENT
        assert what_happened(reason, went=False).title == STAYED
    no_room = "There is no room for it below your limit"
    assert what_happened("budget_reached", went=True).text.startswith(no_room)


BEFORE = {
    "claude_is_off": False, TRANSPORT_DISABLED: False, TRANSPORT_CREDENTIALS_MISSING: False,
    TRANSPORT_KEYCHAIN_SILENT: False, TRANSPORT_PROJECT_MISSING: False, "budget_reached": False,
    "budget_unaccountable": False, "no_connection": True, "context_preview_expired": True,
    "context_preview_missing_or_replayed": True, "context_preview_confirmation_invalid": True,
    "not_written_down": False,
}  # fmt: skip
AFTERWARDS = {
    **dict.fromkeys(STOPPED.values(), False), "auth_error": False, "account_limit": False,
    "model_unavailable": False, "bad_request": False, "no_step": False, "no_answer": True,
    "busy": True, "server_error": True, "invalid_response": True, "workspace_missing": False,
    "retention_too_short": False,
}  # fmt: skip
EITHER = {"broken_off": True, "out_of_time": True, "failed": True}
"""Every reason in ``llm_engine/client.py`` with which somebody's own request can end, and whether
something else may come of it if the same is sent once more. Nobody is sent round in circles."""


@pytest.mark.parametrize(
    ("title", "reasons"), [(STAYED, BEFORE), (WENT, AFTERWARDS), (WHO_KNOWS, EITHER)]
)
def test_every_reason_is_said_in_words(title: str, reasons: dict[str, bool]) -> None:
    unknown = what_happened("something newer")
    assert unknown.title == WHO_KNOWS
    for reason, again in reasons.items():
        trouble = what_happened(reason)
        assert (trouble.title, trouble.again) == (title, again), reason
        assert "_" not in trouble.text and reason not in trouble.text, "no codes"
        assert trouble.text != unknown.text, f"{reason} has no words of its own"
        view = told(replace(shown(), stands="failed", why=reason))
        assert view.text.endswith("Each request can be sent once, so this one is used up.")
        assert bool(view.again) is again


@pytest.mark.parametrize(
    ("reason", "says", "again"),
    [
        (TRANSPORT_DISABLED, "Claude is switched off.", False),
        ("claude_is_off", "Claude is switched off.", False),
        (TRANSPORT_CREDENTIALS_MISSING, "Claude needs a key or a sign-in first.", False),
        (
            TRANSPORT_KEYCHAIN_SILENT,
            "The Keychain does not say whether there is a key. Unlock it first.", True,
        ),
        (
            TRANSPORT_PROJECT_MISSING,
            "Google asks which project pays, and this Mac names none.", False,
        ),
        ("paused", "Cortex is paused, so it does not know what is in front of you.", True),
        ("too_long", "That would be more than Cortex sends at once. Leave something out.", False),
        ("suggestion_over", "The suggestion is over by now.", False),
        ("", "Something went wrong here. Try again in a moment.", True),
        ("something newer", "Something went wrong here. Try again in a moment.", True),
    ],
)  # fmt: skip
def test_why_there_is_nothing_to_read_is_said_in_words(reason: str, says: str, again: bool) -> None:
    view = told(Request("nothing", why=reason))
    assert (view.title, view.text) == ("There is nothing to read.", says)
    assert bool(view.again) is again and view.words == view.send == ""


# -- what came back ---------------------------------------------------------


def suggesting(target: str, kind: str = "open_url") -> Any:
    [step] = PLAN.suggested_actions
    other = step.model_copy(update={"action_type": kind, "label": "the Python docs", "target": target})
    return PLAN.model_copy(update={"suggested_actions": [other]})


def test_an_address_is_shown_by_its_real_name() -> None:
    """Whatever the answer calls it."""

    evil = reply_in(suggesting("https://docs.python.org.evil.example/3/"))
    assert (evil.step, evil.where) == ("the Python docs", "docs.python.org.evil.example")
    without = reply_in(PLAN.model_copy(update={"suggested_actions": []}))
    assert (without.step, without.where) == ("re.match", "")


@pytest.mark.parametrize(
    ("address", "proves"),
    [
        ("https://docs.python.org/3/library/re.html#re.match", True),
        ("http://docs.python.org/3/", False),
        ("file:///etc/passwd", False),
        ("javascript:alert(1)", False),
        ("https://docs.python.org@evil.example/", False),
        ("https://", False),
        ("https://[", False),
        ("", False),
    ],
)
def test_only_a_page_that_proves_whose_it_is_can_be_opened(address: str, proves: bool) -> None:
    assert proves_whose_it_is(address) is proves
    if address:
        assert bool(reply_in(suggesting(address)).address) is proves


def test_what_is_no_page_cannot_be_opened_from_here() -> None:
    """It is a suggestion in words. Nothing on this Mac is changed by it."""

    found = reply_in(suggesting("the third tab", "highlight_tab"))
    assert found.address == "" and found.where == "a tab"


def test_an_answer_that_the_card_did_not_take_says_why() -> None:
    answered = replace(shown(), stands="answered", plan=PLAN)
    assert told(answered).text == "This is what came back. Nothing on this Mac was changed by it."
    assert told(replace(answered, about="int_1")).text.startswith(
        "The suggestion it was about is over by now."
    )


# -- without being shown ----------------------------------------------------


def test_what_somebody_has_said_go_ahead_to_can_be_read_for_as_long_as_it_holds() -> None:
    standing = given(prepared(NOW, kinds=CHOSEN[:3]), at=NOW)
    days = 86_400_000
    assert tell_ahead(standing, NOW, Calendar(UTC)) == (
        "You said so today. To Anthropic may go: what Cortex noticed, your goal, where you are in a"
        " file."
    )
    assert tell_ahead(standing, NOW + days, Calendar(UTC)).startswith("You said so yesterday.")


def test_why_it_is_over_names_both_or_says_that_the_list_has_changed() -> None:
    another = why_over("another_receiver", "Anthropic", "Amazon Bedrock, in the United States")
    assert another == (
        "“Go ahead” was for Anthropic. It ended when Amazon Bedrock, in the United States took its"
        " place."
    )
    assert "has changed" in why_over("other_terms", "Anthropic", "Anthropic")


# -- what has gone ----------------------------------------------------------


def row(came: str = ANSWERED, *, rule: str = "same error", read: bool = False, **how: Any) -> Any:
    question = Question(rule, "Anthropic", "Claude Sonnet 5.6", "every word", read)
    [one] = tell_went([Went("1", NOW, question, came, **how)], NOW, Calendar(UTC)).rows
    return one


def test_a_row_says_when_to_whom_for_how_much_and_whether_somebody_had_read_it() -> None:
    one = row(answer="An answer", micros=12_800)
    assert (one.title, one.when) == ("The same error", "Today at 14:28")
    assert one.line == "To Claude Sonnet 5.6 at Anthropic, for about one cent. You had not read it."
    assert (one.words, one.came, one.reply) == ("every word", "This came back:", "An answer")
    assert row(read=True, rule="").title == "A question of yours"
    assert row(read=True).line.endswith("You had read it.")
    assert row(rule="something newer").title == "Something that Cortex noticed"


@pytest.mark.parametrize(
    ("micros", "at_most", "says"),
    [
        (0, False, "nothing"), (4_000, False, "less than one cent"), (5_100, False, "about one cent"),
        (24_000, False, "about two cents"), (49_100, True, "five cents at most"),
    ],
)  # fmt: skip
def test_the_price_is_the_real_one_or_the_most_it_can_have_been(
    micros: int, at_most: bool, says: str
) -> None:
    assert f", for {says}. " in row(micros=micros, at_most=at_most).line


@pytest.mark.parametrize(
    ("came", "says"),
    [
        ("", "It is on its way."),
        (UNKNOWN, "It may have gone. Cortex ended before anybody could tell."),
        (LATE, "The answer came too late, and was thrown away."),
        ("no_step", "Claude knows nothing that would help here."),
        ("broken_off", "It was broken off."),
        ("auth_error", "The key was not accepted. Look at it in Settings, under Claude."),
        ("something newer", "There was no answer."),
    ],
)
def test_what_came_of_each_is_said_in_words(came: str, says: str) -> None:
    assert row(came).came == says
    assert row(came, answer="{}").came.startswith(says)


def test_others_who_look_on_read_nothing_of_it() -> None:
    assert withheld().rows == () and withheld().withheld
