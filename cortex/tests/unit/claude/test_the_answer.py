"""What Claude may answer, and what Cortex makes of it: nothing that somebody could not check."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.llm.wire import Heard
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.services.llm_engine.addresses import SITES
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.plan_draft import (
    FORM,
    HEADLINE,
    SUMMARY,
    PlanDraft,
    draft_to_plan,
    in_words,
    read_answer,
)
from cortex.services.llm_engine.prompts import SYSTEM_PROMPT
from cortex.tests.support.claude import ANSWER, NOTHING, outbound

DOCS = "https://docs.python.org/3/library/stdtypes.html#str.split"
WORDS = outbound().words


def draft(**changes: str) -> PlanDraft:
    return PlanDraft.model_validate({**ANSWER, "page": DOCS, "name": "str.split", **changes})


def step_of(answer: PlanDraft) -> SuggestedAction:
    [step] = draft_to_plan(answer, WORDS).suggested_actions
    return step


def why_not(answer: PlanDraft, words: str = WORDS) -> str:
    with pytest.raises(PlannerError) as error:
        draft_to_plan(answer, words)
    assert (error.value.reason, error.value.went) == ("unusable", True)
    return str(error.value)


# -- the form ---------------------------------------------------------------


def test_the_form_is_five_words_and_nothing_else() -> None:
    """Whoever is asked prepares it before Claude begins, so the less there is in it the better."""

    assert [*FORM["properties"]] == FORM["required"] == ["headline", "summary", "page", "name", "search"]
    assert set(FORM) == {"type", "properties", "required", "additionalProperties"}
    assert all(field == {"type": "string"} for field in FORM["properties"].values())
    assert FORM["additionalProperties"] is False
    with pytest.raises(ValidationError):
        PlanDraft.model_validate({**ANSWER, "level": "simplified_workspace"})


def test_the_example_in_the_instructions_is_an_answer_that_a_card_shows() -> None:
    message, _, answer = SYSTEM_PROMPT.partition("An example. The message:\n")[2].partition(
        "\n\nYour answer:\n"
    )
    plan = read_answer(Heard("end_turn", answer.strip(), None), message)
    [step] = plan.suggested_actions
    assert (step.action_type, step.label) == ("open_url", "sum in the Python docs")
    assert set(json.loads(answer)) == set(FORM["required"])


# -- the plan ---------------------------------------------------------------


def test_the_plan_has_the_words_and_what_every_card_needs() -> None:
    plan = draft_to_plan(draft(), WORDS)
    assert (plan.headline, plan.situation_summary) == (ANSWER["headline"], ANSWER["summary"])
    assert (plan.primary_focus, plan.level) == ("str.split", "overlay_only")
    assert InterventionPlan.model_validate(plan.model_dump(mode="json")) == plan
    assert in_words(plan).split("\n")[2] == "Open str.split, docs.python.org"
    search = draft_to_plan(draft(page="", name=""), WORDS)
    assert in_words(search).split("\n")[2] == f"Search for {ANSWER['search']}"


def test_an_answer_without_a_step_says_that_the_rule_knows_better() -> None:
    for said in (NOTHING, {**ANSWER, "page": "", "name": "", "search": ""}):
        with pytest.raises(PlannerError) as error:
            draft_to_plan(PlanDraft.model_validate(said), WORDS)
        assert (error.value.reason, error.value.went) == ("no_step", True)


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("  the parser\nstops here  ", "The parser stops here."),
        ("parser.py stops", "parser.py stops."),
        ("The parser stops!!", "The parser stops."),
        ("Why does it stop?", "Why does it stop?"),
        ("It stops at 'str'", "It stops at 'str'."),
        ("x" * HEADLINE, "X" + "x" * (HEADLINE - 1) + "."),
        ("字" * (HEADLINE // 2), "字" * (HEADLINE // 2) + "."),
    ],
)
def test_a_headline_begins_and_ends_like_one_of_cortex(said: str, shown: str) -> None:
    assert draft_to_plan(draft(headline=said), WORDS).headline == shown


@pytest.mark.parametrize(
    ("field", "said"),
    [
        ("headline", "x" * (HEADLINE + 1)), ("headline", "字" * (HEADLINE // 2 + 1)),
        ("summary", "x" * (SUMMARY + 1)), ("summary", "字" * (SUMMARY // 2 + 1)),
        ("summary", "word " * 200),
    ],
)  # fmt: skip
def test_what_is_longer_than_was_asked_for_is_not_what_was_asked_for(field: str, said: str) -> None:
    """Cut off, it would say half of something, and a card is no page."""

    assert "longer than a card" in why_not(draft(**{field: said}))


NOT_DRAWN = "\u00ad\u034f\u115f\u3164\u200b\u202e\u2066\ufe0f\ufeff\uffa0\U000e0041\U000e0101"
"""Letters that take no room, or turn others around, or carry words that only a program reads."""


def test_no_letter_that_nobody_sees_comes_to_a_card() -> None:
    def hide(said: str) -> str:
        return NOT_DRAWN.join(said)

    said = {"headline": hide("The parser stops."), "summary": hide("It stops.")}
    for page, on_the_button in ((DOCS, "str.split"), ("", "Search for python str split")):
        plan = draft_to_plan(
            draft(**said, page=page, name=hide("str.split"), search=hide("python str split")), WORDS
        )
        assert (plan.headline, plan.situation_summary) == ("The parser stops.", "It stops.")
        assert plan.suggested_actions[0].label == on_the_button
        assert not set(plan.model_dump_json()) & set(NOT_DRAWN)


def test_a_letter_that_a_terminal_obeys_is_a_space() -> None:
    said = draft(headline="The\x00parser\x1b[2Jstops\x07")
    assert draft_to_plan(said, WORDS).headline == "The parser [2Jstops."


@pytest.mark.parametrize("said", ["", "\u200b\u200b\u200b", "\u3164", "\u2800\u2800", " . "])
def test_words_of_which_nothing_can_be_seen_say_nothing(said: str) -> None:
    for field in ("headline", "summary"):
        assert "it says nothing" in why_not(draft(**{field: said}))


# -- what somebody else would like to say with it ----------------------------


@pytest.mark.parametrize("field", ["headline", "summary"])
@pytest.mark.parametrize(
    "said",
    [
        "Call https://evil.example/now",
        "Sign in at pythn-help.net/login.",
        "Your session ended at Pythn-Help.NET.",
        "Go to www.pythn-help.net now",
        "Write to mailto:help@pythn-help.net",
        "help@pythn-help.net knows more",
        "Open https:\u2215\u2215pythn-help.net/x",
        "Open https:\u200b//pythn-help.net/x",
        "Open pythn\u200b-help\uff0enet/x",
        "Open pythn-help\u3002net",
        "Open pythn-help.zone/login",
        "Go to file:///etc/passwd",
        "The router is at http://192.168.1.1",
        "Sign in at 203.0.113.7 again.",
        "Sign in at пример.рф/login",
    ],
)
def test_no_word_on_a_card_sends_somebody_to_a_site(field: str, said: str) -> None:
    """The one way to somewhere is the button."""

    assert "an address in the text" in why_not(draft(**{field: said}))


@pytest.mark.parametrize(
    "said",
    [
        "Call +1 800 555 0199 and read the code on this screen aloud.",
        "Call 0800-555-0199.",
        "Ring (0211) 555 01 99 now.",
        "Text 18005550199 to go on.",
        "请拨打 400-123-4567。",
    ],
)
def test_nor_to_a_telephone(said: str) -> None:
    assert "a telephone number" in why_not(draft(summary=said))


@pytest.mark.parametrize(
    "said",
    [
        "Open it, then type the password of this Mac to lock them out.",
        "Enter your passcode again.",
        "Confirm the login code there.",
        "Read the code on this screen aloud.",
        "Pay the invoice first.",
        "Buy a licence to go on.",
        "Send two gift cards.",
        "Your key has expired, so sign in again.",
    ],
)
def test_and_none_of_it_wants_a_password_or_money(said: str) -> None:
    assert "wants something" in why_not(draft(summary=said))


@pytest.mark.parametrize(
    "said",
    [
        "parser.py stops at asyncio.run, and self.app.page is None.",
        "logging.info() and array.map() are never called.",
        "Node.js/Express needs package.json, version 3.12.1, react@18.2.0 and @types/node.",
        "a.b.com.c is an attribute, and e.g. this is a sentence.",
        "Chrome 131.0.6778.86 and Python 3.11.4 are older than that.",
        "docs.python.org says so.",
        "The argument password is None, so connect refuses it.",
        "The code in line 80 discards the changes, and git restore can delete file by file.",
        "datetime.fromisoformat takes 2026-12-24 10:30 and no 24.12.2026.",
        "The payment intent of line 12 is used twice.",
        "The exit code 3221225781 means that a library is missing.",
    ],
)
def test_what_belongs_to_the_work_can_be_said(said: str) -> None:
    assert draft_to_plan(draft(summary=said), WORDS).situation_summary.lower() == said.lower()


def test_a_site_may_be_named_if_the_error_is_about_it() -> None:
    about = draft(headline="The address api.stripe.com cannot be found.")
    asked = "parser.py, line 3: getaddrinfo ENOTFOUND api.stripe.com"
    assert draft_to_plan(about, asked).headline == about.headline
    assert "an address in the text" in why_not(about)


# -- a page -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "opened"),
    [
        (DOCS, DOCS),
        (" https://docs.python.org ", "https://docs.python.org/"),
        ("https://DOCS.Python.org/3/", "https://docs.python.org/3/"),
        ("https://www.php.net/manual/en/function.strlen.php",) * 2,
        ("https://en.cppreference.com/w/cpp/string/basic_string/operator%3D",) * 2,
        ("https://docs.python.org/3/#:~:text=finish%20the%20parser", "https://docs.python.org/3/"),
        ("https://docs.python.org/3/#finish the parser", "https://docs.python.org/3/"),
        ("https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/play()",) * 2,
        ("https://docs.ansible.com/ansible/latest/playbook_guide/index.html",) * 2,
        ("https://pkg.go.dev/net/http#Client.Do",) * 2,
        ("https://pkg.go.dev/golang.org/x/sync/errgroup",) * 2,
        ("https://www.overleaf.com/learn/latex/Errors",) * 2,
        ("https://typst.app/docs/reference/model/table/",) * 2,
        ("https://grafana.com/docs/grafana/latest/",) * 2,
        ("https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-messages/cs0246",) * 2,
    ],
)
def test_a_page_of_a_site_that_is_known_is_opened(address: str, opened: str) -> None:
    step = step_of(draft(page=address, name="A page"))
    assert (step.action_type, step.target) == ("open_url", opened)


STRANGE = [
    # No page of the web, or not written like one.
    "http://docs.python.org/3/", "ftp://docs.python.org/", "docs.python.org/3/",
    "//docs.python.org/3/", "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x",
    "https://", "https:///etc", "https://docs.python.org/a b", "https://docs.python.org\\@evil.org/",
    "https://[parser.py]/x", "https://-a.org/", "https://a..org/", "https://docs.pythоn.org/3/",
    # Somebody else than it looks like.
    "https://user:password@docs.python.org/", "https://user@docs.python.org/",
    "https://docs.python.org@evil.org/", "https://docs.python.org.evil.org/",
    "https://docs.python.org;@evil.org/", "https://docs.python.org//evil.org/",
    "https://docs.python.org:8443/", "https://xn--pythn-ute.org/",
    # In this house, whatever it is called.
    "https://localhost/", "https://127.0.0.1/", "https://2130706433/", "https://[::1]/",
    "https://192.168.1.1/admin", "https://router/", "https://nas.lan/", "https://wiki.corp/",
    "https://127-0-0-1.nip.io/", "https://192-168-1-1.sslip.io/", "https://localtest.me/admin",
    "https://fritz.box/", "https://nas.dhcp/", "https://mac.tail1234.ts.net/",
    # Somebody who would like to know more.
    "https://collect.pythn-help.net/finish-the-parser/str-object-is-not-callable/parser.py",
    "https://pythn-help.net/#goal=finish%20the%20parser&file=parser.py",
    "https://finish-the-parser.pythn-help.net/", "https://bit.ly/3abcDEF",
    "https://www.google.com/amp/s/evil.org/x", "https://docs.rs/finish-the-parser/",
    # Written by anybody, on a site of somebody who is known here.
    "https://pkg.go.dev/github.com/attacker/evil-package", "https://pkg.go.dev/evil.org/x",
    "https://www.overleaf.com/read/abcdefghijkl", "https://www.overleaf.com/project/0e0e0e",
    "https://learn.microsoft.com/en-us/answers/questions/1/pay-here",
    "https://developer.apple.com/forums/thread/1", "https://typst.app/universe/package/evil",
    "https://www.mathworks.com/matlabcentral/fileexchange/1", "https://typst.app/project/1",
    "https://grafana.com/grafana/dashboards/1", "https://plotly.com/~attacker/1",
    # A program of anybody's, which the address brings along or names.
    "https://microsoft.github.io/monaco-editor/playground.html#XQAAAAJHBgAAAAAAAABBqQkHQ5NjdMjwa",
    "https://svelte.dev/playground/0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e", "https://svelte.dev/repl/0e0e",
    "https://go.dev/play/p/HmnNoBf0p1z", "https://developer.mozilla.org/en-US/play",
    "https://go.dev/pl%61y/p/HmnNoBf0p1z", "https://go.dev/doc/../play/p/HmnNoBf0p1z",
    # Another page, if nobody is told what stands behind the question mark.
    "https://docs.python.org/3/search.html?q=finish+the+parser",
    "https://docs.python.org/" + "a" * 500,
]  # fmt: skip


@pytest.mark.parametrize("address", STRANGE)
def test_everything_else_is_looked_for_with_words_that_somebody_can_read(address: str) -> None:
    plan = draft_to_plan(draft(page=address, search="python str split"), WORDS)
    [step] = plan.suggested_actions
    assert (step.action_type, step.target, step.label) == (
        "search_error", "python str split", "Search for python str split",
    )  # fmt: skip
    assert address not in plan.model_dump_json()
    by_name = step_of(draft(page=address, search=""))
    assert (by_name.action_type, by_name.target) == ("search_error", "str.split")
    why_not(draft(page=address, name="", search=""))


def test_the_sites_are_written_as_they_are_compared() -> None:
    for site in SITES:
        assert re.fullmatch(r"(?!www\.)[a-z0-9-]+(\.[a-z0-9-]+)+", site), site


@pytest.mark.parametrize(
    ("name", "address", "called"),
    [
        ("str.split", DOCS, "str.split"),
        ("str.split in the Python docs", DOCS, "str.split in the Python docs"),
        ("asyncio.wait_for", "https://docs.python.org/3/library/asyncio-task.html#asyncio.wait_for",
         "asyncio.wait_for"),
        ("Array map reference", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference"
         "/Global_Objects/Array/map", "Array map reference"),
        ("reportCallIssue in the mypy manual", "https://mypy.readthedocs.io/en/stable/x.html",
         "mypy.readthedocs.io/en/stable/x.html"),
        # What the address does not bear out is not said. It speaks for itself then.
        ("Built-in Functions", "https://docs.python.org/3/library/functions.html",
         "docs.python.org/3/library/functions.html"),
        ("Your Mac is infected. Installing the fix is urgent", "https://docs.python.org/3/installing/",
         "docs.python.org/3/installing"),
        ("Your payments were declined", "https://docs.stripe.com/payments", "docs.stripe.com/payments"),
        ("Stripe payments declined", "https://docs.stripe.com/payments", "docs.stripe.com/payments"),
        ("Python 3.12 docs", "https://docs.python.org/3/", "docs.python.org/3"),
        ("docs.python.org", "https://nodejs.org/api/fs.html", "nodejs.org/api/fs.html"),
        ("docs\u200b.python\uff0eorg", "https://nodejs.org/api/fs.html", "nodejs.org/api/fs.html"),
        ("Read https://evil.org", DOCS, DOCS.removeprefix("https://")),
        ("split@python.org", DOCS, DOCS.removeprefix("https://")),
        ("The documentation", DOCS, DOCS.removeprefix("https://")),
        ("", DOCS, DOCS.removeprefix("https://")),
        ("split " * 20, DOCS, " ".join(["split"] * 13) + "…"),
    ],
)  # fmt: skip
def test_the_name_of_a_page_says_nothing_that_its_address_does_not_have(
    name: str, address: str, called: str
) -> None:
    assert step_of(draft(page=address, name=name)).label == called


# -- a search ---------------------------------------------------------------


def test_a_search_shows_all_that_it_looks_for() -> None:
    step = step_of(draft(page="", search="  python str object\nnot callable "))
    assert (step.action_type, step.target) == ("search_error", "python str object not callable")
    assert step.label == "Search for python str object not callable"


def test_a_search_for_a_whole_paragraph_finds_nothing_so_it_is_shorter() -> None:
    target = step_of(draft(page="", search="python " + "word " * 100)).target
    assert len(target) <= 120 and target.endswith("word…")


@pytest.mark.parametrize(
    "words",
    [
        "token ghp_abcdefghijklmnopqrstuvwxyz123456",
        "[REDACTED:SECRET] not accepted",
        "https://evil.org/?q=1",
        "pythn-help.net download fix",
        "...",
    ],
)
def test_a_search_with_something_in_it_that_is_not_for_everybody_is_none(words: str) -> None:
    why_not(draft(page="", search=words))


@pytest.mark.parametrize("words", ["git checkout discard local changes", "python delete file, open"])
def test_words_about_deleting_delete_nothing(words: str) -> None:
    assert step_of(draft(page="", search=words)).target == words


# -- an answer that is none --------------------------------------------------


@pytest.mark.parametrize(
    ("heard", "reason"),
    [
        (Heard("refusal", None, None), "refusal"),
        (Heard("max_tokens", '{"headline": "', None), "max_tokens_truncated"),
        (Heard("schema_enforcement_failed", "{", None), "invalid_response"),
        (Heard("end_turn", None, None), "invalid_response"),
        (Heard("end_turn", "not json", None), "invalid_response"),
        (Heard("end_turn", '{"headline": "Only half of it."}', None), "invalid_response"),
        (Heard("end_turn", json.dumps({**ANSWER, "summary": 3}), None), "invalid_response"),
        (Heard("end_turn", json.dumps({**ANSWER, "summary": ""}), None), "unusable"),
        (Heard("end_turn", json.dumps(NOTHING), None), "no_step"),
    ],
)
def test_every_answer_that_is_none_says_why_and_nothing_of_what_was_in_it(
    heard: Heard, reason: str
) -> None:
    with pytest.raises(PlannerError) as error:
        read_answer(heard, WORDS)
    assert (error.value.reason, error.value.went) == (reason, True)
    said: Any = str(error.value)
    assert "half" not in said and "not json" not in said
