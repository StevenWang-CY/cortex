"""A request to Claude in words: what would go, whether it went, and what is said about it later."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC
from typing import Any

import pytest

from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig, ProviderId
from cortex.libs.llm.providers import route
from cortex.libs.ports.spending import Verdict
from cortex.libs.ports.went import ANSWERED, LATE, UNKNOWN, Question, Went
from cortex.libs.schemas.views import RequestView
from cortex.scripts.request_contracts import A_SECRET, CODE, PROBLEM, prepared
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.client import CLAUDE_IS_OFF, KEYCHAIN_SILENT, NO_KEY, NO_PROJECT
from cortex.services.llm_engine.plan_draft import STOPPED
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import (
    Fate,
    Over,
    Request,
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
CALENDAR = Calendar(UTC)
WENT, STAYED, WHO_KNOWS = (
    "It went, and nothing came of it.",
    "It did not go.",
    "Cortex can’t tell if it went.",
)


def shown(**how: Any) -> Request:
    return Request("shown", f"ask_{'a' * 43}", "int_1", "same error", prepared(NOW, **how))


def example(code: str | None = CODE, **how: Any) -> Request:
    return Request("shown", f"ask_{'a' * 43}", seen=prepared(NOW, None, code, **how))


def told(request: Request, now: int = NOW, **how: Any) -> RequestView:
    return tell_request(request, now, rev=1, **how)


# -- one request ------------------------------------------------------------


def test_every_word_is_shown_as_it_would_go() -> None:
    odd = "\n\n   three spaces, a tab\t, <b>no markup</b>, 中文  \n"
    request = shown(code=odd)
    assert request.seen is not None and "<b>no markup</b>, 中文" in request.seen.outbound.words
    for stands in ("shown", "sending", "failed"):
        assert told(replace(request, stands=stands)).words == request.seen.outbound.words
    assert told(replace(shown(seconds=-1))).words


def test_the_window_says_what_it_is_for_and_the_example_what_comes_after_it() -> None:
    error = told(shown())
    assert (error.title, error.text, error.send) == (
        "This is what Claude would get.",
        "Claude may have something better for the error on the card. If so, that comes on the card instead.",
        "Send it once",
    )
    problem = told(replace(shown(facts=PROBLEM), rule="hard problem"))
    assert "for the problem on the card" in problem.text
    one = told(example())
    assert (one.title, one.send) == ("An example of what Claude would get.", "Go ahead")
    assert one.text == (
        "The error is made up, and stays here. After “Go ahead” Cortex asks like this about errors and"
        " hard problems, without showing you."
    )
    assert one.holds == (
        "Never in a pause, while others can see this screen, or if Cortex takes something in it for a"
        " secret. It does not know every one."
    )
    assert error.holds == problem.holds == "", "whoever reads it decides it"


@pytest.mark.parametrize(
    ("through", "who", "keeps"),
    [
        ("direct", "Anthropic", "Anthropic deletes it within 30 days."),
        (
            "bedrock", "Amazon Bedrock, in the United States",
            "Amazon Bedrock says that it keeps none of it.",
        ),
        (
            "vertex", "Google Vertex AI, wherever there is room",
            "Google Vertex AI says that it keeps none of it.",
        ),
    ],
)  # fmt: skip
def test_one_line_says_how_long_it_is_kept_and_what_it_can_cost(
    through: ProviderId, who: str, keeps: str
) -> None:
    before = told(shown(through=through))
    assert before.keeps == f"{keeps} It can cost five cents at most."
    assert before.rules == route(LLMConfig(provider=through)).provider.rules
    one = told(example(through=through))
    assert one.keeps == (
        f"One like it goes to Claude Sonnet 5.6 at {who}. {keeps} Each can cost five cents at most."
    )
    # Once there is nothing to send, nobody has to know that.
    for over in (shown(seconds=-1), replace(shown(), stands="failed", why="no_step")):
        assert (told(over).keeps, told(over).rules) == ("", "")


def test_whoever_has_a_contract_reads_that_cortex_goes_by_their_word() -> None:
    contract = LLMPrivacyConfig(provider_retention_mode="zero_data_retention_contract")
    request = shown()
    assert request.seen is not None
    seen = replace(request.seen, way=route(LLMConfig(privacy=contract)))
    assert told(replace(request, seen=seen)).keeps.startswith(
        "You have agreed with Anthropic that it keeps none of it. Cortex can’t check that."
    )


@pytest.mark.parametrize(
    ("request_", "note"),
    [
        (shown(), ""),
        (shown(along=False), ""),
        (shown(code=None), "There is none now that belongs to it."),
        (example(), ""),
        (example(along=False), ""),
        (example(None), "There is none now, so these lines are made up."),
    ],
    ids=["there", "left out", "none", "example", "example without", "made up"],
)
def test_beside_the_switch_stands_what_nobody_would_expect(request_: Request, note: str) -> None:
    assert told(request_).code == note


def test_there_is_a_switch_only_where_it_does_something() -> None:
    assert told(replace(shown(facts=PROBLEM), rule="hard problem")).code is None
    assert told(shown(seconds=-1)).code == "", "the next one can have it"
    for stands in ("sending", "failed"):
        assert told(replace(shown(), stands=stands)).code is None


def test_of_a_secret_it_says_that_it_was_taken_out_or_that_such_a_one_would_stay() -> None:
    assert told(shown(code=A_SECRET)).secret == "One secret was taken out."
    assert told(shown()).secret == told(example()).secret == ""
    one = told(example(A_SECRET))
    assert one.secret == "There is one secret in it, so a request like this would stay here."
    assert one.send == "Go ahead"


def test_when_its_time_is_over_it_can_be_read_and_made_anew() -> None:
    for request, note in (
        (shown(seconds=0), "Its time is over. Nothing was sent."),
        (example(seconds=-60), "Its time is over."),
    ):
        view = told(request)
        assert (view.phase, view.send, view.again) == ("over", "", "Show it anew")
        assert view.note == note and view.words
    assert told(shown(seconds=0.001)).phase == "shown"


@pytest.mark.parametrize(
    ("micros", "says"),
    [(49_100, "five cents"), (50_000, "five cents"), (50_001, "six cents"), (200, "one cent")],
)
def test_it_never_costs_more_than_it_says(micros: int, says: str) -> None:
    request = shown()
    assert request.seen is not None
    seen = replace(request.seen, most=micros)
    assert told(replace(request, seen=seen)).keeps.endswith(f"It can cost {says} at most.")


def test_without_room_there_is_no_button_and_somebody_who_reads_an_example_needs_none() -> None:
    no_room = told(shown(room=Verdict(False, "enough")))
    assert (no_room.send, no_room.note) == ("", "There is no room for it below your limit.")
    alone = told(shown(room=Verdict(False, "out of touch")))
    assert (alone.send, alone.note) == (
        "", "Your other Macs can’t be reached, so Cortex can’t tell what is left of the limit.",
    )  # fmt: skip
    assert told(example(room=Verdict(False, "enough"))).send, "that is for later ones"
    assert told(shown(room=Verdict(False, "not yet"))) == told(shown()), "by the press it is there"


@pytest.mark.parametrize("stands", ["shown", "sending", "failed"])
def test_while_others_look_on_there_is_nothing_of_it(stands: Any) -> None:
    view = told(replace(shown(), stands=stands), watched=True)
    assert (view.title, view.text) == (
        "Others may see this screen.", "What is said to Claude is hidden meanwhile.",
    )  # fmt: skip
    assert (view.phase, view.about) == (stands, "int_1")
    empty = view.model_dump(exclude={"rev", "about", "phase", "title", "text"})
    assert not any(empty.values()), empty


# -- whether it went --------------------------------------------------------


@pytest.mark.parametrize(
    ("replies", "dollars", "title"),
    [
        ([Reply(message(text("not json")))] * 2, 20, WENT),
        ([Reply(message(stopped="refusal"))], 20, WENT),
        ([Reply(message(stopped="max_tokens"))], 20, WENT),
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
    CLAUDE_IS_OFF: False, NO_KEY: False, KEYCHAIN_SILENT: True, NO_PROJECT: False,
    "budget_reached": False, "out_of_touch": True, "budget_elsewhere": True,
    "budget_unaccountable": False,
    "not_written_down": False, "no_connection": True, "too_late": True, "not_there": False,
}  # fmt: skip
AFTERWARDS = {
    **dict.fromkeys(STOPPED.values(), False), "auth_error": False, "account_limit": False,
    "model_unavailable": False, "bad_request": False, "no_step": False, "no_answer": True,
    "busy": True, "server_error": True, "invalid_response": True, "workspace_missing": False,
    "retention_too_short": False, "unusable": False,
}  # fmt: skip
EITHER = {"broken_off": True, "out_of_time": True, "failed": True}
"""Every reason with which somebody's own request can end, and whether something else may come of it
if the same is sent once more. Nobody is sent round in circles."""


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
        assert reason == "failed" or trouble.text != unknown.text, f"{reason} has no words of its own"
        view = told(replace(shown(), stands="failed", why=reason))
        assert (view.title, view.text) == (title, trouble.text)
        assert bool(view.again) is again


@pytest.mark.parametrize(
    ("reason", "says", "again"),
    [
        (CLAUDE_IS_OFF, "Claude is switched off.", False),
        (NO_KEY, "Claude needs a key or a sign-in first.", False),
        (KEYCHAIN_SILENT, "The Keychain does not say whether there is a key. Unlock it first.", True),
        ("not_there", "The suggestion is over by now.", False),
        ("", "Something went wrong in Cortex itself.", True),
    ],
)
def test_why_there_is_nothing_to_read_is_said_in_words(reason: str, says: str, again: bool) -> None:
    view = told(Request("nothing", about="int_1", why=reason))
    assert (view.title, view.text) == ("There is nothing to read.", says)
    assert bool(view.again) is again and view.words == view.send == ""


def test_an_answer_that_the_card_did_not_take_can_be_read_where_it_stands() -> None:
    view = told(replace(shown(), stands="failed", why="suggestion_over", went=True))
    assert view.title == "The suggestion is over."
    assert view.text.endswith("The answer is in Settings, under Claude.") and view.again == ""


# -- without being shown ----------------------------------------------------


def test_what_somebody_has_said_go_ahead_to_can_be_read_for_as_long_as_it_holds() -> None:
    without, days = given(LLMConfig(), code=False, at=NOW), 86_400_000
    assert tell_ahead(without, NOW, CALENDAR) == "You said so today, to an example without the code."
    with_it = given(LLMConfig(), code=True, at=NOW)
    assert tell_ahead(with_it, NOW + days, CALENDAR) == (
        "You said so yesterday, to an example with the code."
    )


@pytest.mark.parametrize(
    ("over", "says"),
    [
        (
            Over("another_receiver", "Anthropic", 30, "Amazon Bedrock, in the United States", 0),
            "“Go ahead” was for Anthropic. It ended when you chose Amazon Bedrock.",
        ),
        (
            Over(
                "another_receiver", "Google Vertex AI, in the European Union", 0,
                "Google Vertex AI, wherever there is room", 0,
            ),
            "“Go ahead” was for Google Vertex AI, in the European Union. It ended when you chose Google"
            " Vertex AI, wherever there is room.",
        ),
        (
            Over("with_the_code", "Anthropic", 30, "Anthropic", 30),
            "“Go ahead” was for requests without the code in sight. Read an example with it.",
        ),
        (
            Over("kept_longer", "Amazon Bedrock, in Europe", 0, "Amazon Bedrock, in Europe", 30),
            "“Go ahead” was for requests that Amazon Bedrock does not keep. It would keep these for up to"
            " 30 days.",
        ),
        (
            Over("kept_longer", "Anthropic", 7, "Anthropic", 30),
            "“Go ahead” was for requests that Anthropic keeps for up to 7 days. It would keep these for up"
            " to 30 days.",
        ),
        (
            Over("other_terms", "Anthropic", 30, "Anthropic", 30),
            "What may go to Claude has changed since you said “Go ahead”. Read an example again.",
        ),
    ],
)  # fmt: skip
def test_why_it_is_over(over: Over, says: str) -> None:
    assert why_over(over) == says


# -- what has gone ----------------------------------------------------------


def went(came: str = ANSWERED, *, read: bool = False, **how: Any) -> Went:
    words = "The same error for eight minutes.\nEvery other word."
    question = Question(how.pop("receiver", "Anthropic"), "Claude Sonnet 5.6", words, read)
    return Went(how.pop("name", "1"), NOW, question, came, **how)


def row(one: Went, fate: Fate | None = None) -> Any:
    [only] = tell_went([one], lambda name: fate, NOW, CALENDAR).rows
    return only


def test_a_row_begins_with_what_had_happened_and_goes_on_with_what_became_of_it() -> None:
    one = row(went(answer="An answer", micros=12_800), Fate(True, "kept"))
    assert (one.title, one.line) == (
        "The same error for eight minutes.", "Today at 14:28. You opened it.",
    )  # fmt: skip
    assert one.words.endswith("Every other word.")
    assert (one.came, one.reply) == (
        "You had not read it. This came back, for about one cent:", "An answer",
    )  # fmt: skip
    assert row(went(read=True)).came.startswith("You had read it.")


@pytest.mark.parametrize(
    ("second", "line"),
    [
        ("parser.py, line 88 (Pyright, reportCallIssue): 'str' is not callable", "parser.py, line 88. "),
        ("a (copy), line 3.py, line 7: line 9 is missing", "a (copy), line 3.py, line 7. "),
        ("Koko Eating Bananas, on LeetCode, filed under Binary Search.", ""),
        ("Of line 88 nobody knows anything", ""),
    ],
)
def test_of_an_error_a_row_says_where_it_was(second: str, line: str) -> None:
    """Most of them begin with the same words, and somebody wants to know which is which."""

    question = Question("Anthropic", "Claude Sonnet 5.6", f"The same error.\n{second}\nMore.", False)
    assert row(replace(went(), question=question)).line.startswith(f"{line}Today at 14:28.")


@pytest.mark.parametrize(
    ("came", "fate", "says"),
    [
        (ANSWERED, Fate(True, "kept"), "You opened it."),
        (ANSWERED, Fate(True, "taken_up"), "You opened it."),
        (ANSWERED, Fate(True, "undone"), "You opened it, and took it back."),
        (ANSWERED, Fate(True, "failed"), "You opened it, and that did not work."),
        (ANSWERED, Fate(True, "turned_down"), "You passed over it."),
        (ANSWERED, Fate(True, "run_out"), "You passed over it."),
        (ANSWERED, Fate(True, None, open=True), "It is on the card."),
        (ANSWERED, Fate(True, "kept", open=True), "You opened it."),
        (ANSWERED, Fate(True, None), "It was gone before you had decided."),
        (ANSWERED, None, "It was over before anything could be shown."),
        ("no_step", Fate(False, "kept"), "Cortex’s own step came instead."),
        (LATE, Fate(False, None, open=True), "Cortex’s own step came instead."),
        ("busy", None, ""),
        (UNKNOWN, None, "It may have gone."),
        ("", None, "It is on its way."),
    ],
)
def test_a_row_says_what_became_of_it(came: str, fate: Fate | None, says: str) -> None:
    assert row(went(came), fate).line.removeprefix("Today at 14:28.").strip() == says


def test_who_got_them_is_said_once_unless_it_differs() -> None:
    here, there = went(micros=5_400), went(name="2", receiver="Amazon Bedrock, in Europe", micros=100)
    alike = tell_went([here, replace(here, name="3")], lambda name: None, NOW, CALENDAR)
    assert (alike.title, alike.text) == (
        "Two requests in the last seven days.",
        "To Claude Sonnet 5.6 at Anthropic, for two cents in all.",
    )
    assert not any("Anthropic" in one.line for one in alike.rows)
    mixed = tell_went([here, there], lambda name: None, NOW, CALENDAR)
    assert mixed.text == "To Claude, for less than a cent in all."
    assert [one.line.endswith(f"{whose}.") for one, whose in zip(
        mixed.rows, ("To Claude Sonnet 5.6 at Anthropic", "at Amazon Bedrock, in Europe"), strict=True
    )] == [True, True]  # fmt: skip
    nobody_knows = tell_went([replace(here, at_most=True)], lambda name: None, NOW, CALENDAR)
    assert nobody_knows.text.endswith("for one cent at most.")
    nothing = tell_went([], lambda name: None, NOW, CALENDAR)
    assert (nothing.title, nothing.text, nothing.rows) == (
        "Nothing went in the last seven days.", "", (),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("micros", "at_most", "says"),
    [
        (0, False, "less than one cent"), (4_000, False, "less than one cent"),
        (5_100, False, "about one cent"), (24_000, False, "about two cents"),
        (49_100, True, "five cents at most"),
    ],
)  # fmt: skip
def test_the_price_is_the_real_one_or_the_most_it_can_have_been(
    micros: int, at_most: bool, says: str
) -> None:
    assert row(went(micros=micros, at_most=at_most)).came.endswith(f", for {says}:")


@pytest.mark.parametrize(
    ("came", "says"),
    [
        ("", "Nothing has come back yet."),
        (UNKNOWN, "It may have gone: Cortex ended before anybody could tell."),
        (LATE, "The answer came too late, for about one cent, and was thrown away."),
        ("no_step", "Claude knows nothing that would help more."),
        ("broken_off", "It was broken off."),
        ("auth_error", "The key was not accepted. Look at it in Settings, under Claude."),
        ("something newer", "Something went wrong in Cortex itself."),
    ],
)
def test_what_came_of_each_is_said_in_words(came: str, says: str) -> None:
    assert row(went(came, micros=5_400)).came == f"You had not read it. {says}"


def test_what_cortex_would_not_show_on_a_card_can_be_read_here() -> None:
    one = row(went("unusable", answer="Call this number.", micros=5_400))
    assert one.came == (
        "You had not read it. What came back could not be used. This came back, for about one cent:"
    )
    assert one.reply == "Call this number."


def test_others_who_look_on_read_nothing_of_it() -> None:
    assert withheld().rows == ()
    assert withheld().text == "What went to Claude is hidden meanwhile."
