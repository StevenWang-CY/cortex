"""What Claude may answer, and what Cortex makes of it: nothing that somebody could not check."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.services.intervention_engine.planner import OpenTab, prepare_plan
from cortex.services.llm_engine.addresses import SITES
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Outbound
from cortex.services.llm_engine.plan_draft import (
    PlanDraft,
    draft_to_plan,
    structured_output_schema,
)
from cortex.tests.support.claude import FACTS, WORK, outbound

EMPTY = dict.fromkeys(("address", "name", "search", "tab", "line"))
DOCS = "https://docs.python.org/3/library/stdtypes.html#str.split"


def draft(kind: str = "open_page", **step: Any) -> PlanDraft:
    given = step or {"address": DOCS, "name": "str.split"}
    return PlanDraft.model_validate(
        {
            "headline": "A name hides the function str.",
            "step": {"kind": kind, **EMPTY, **given},
            "summary": "Line 80 gives a variable the name str.",
        }
    )


SHOWN = outbound()
TAB = SHOWN.here.tabs[0]


def step_of(answer: PlanDraft, shown: Outbound = SHOWN) -> SuggestedAction:
    [step] = draft_to_plan(answer, shown).suggested_actions
    return step


def why_not(answer: PlanDraft, shown: Outbound = SHOWN) -> str:
    with pytest.raises(PlannerError) as error:
        draft_to_plan(answer, shown)
    assert (error.value.reason, error.value.went) == ("invalid_response", True)
    return str(error.value)


# -- the form ---------------------------------------------------------------


def nodes(schema: Any) -> Iterator[dict[str, Any]]:
    """Every part of a schema, without the names of properties, which are not keywords."""

    if isinstance(schema, list):
        for item in schema:
            yield from nodes(item)
    elif isinstance(schema, dict):
        yield schema
        for key, value in schema.items():
            for part in value.values() if key in ("properties", "$defs") else (value,):
                yield from nodes(part)


def test_every_object_is_closed_and_every_field_has_to_be_there() -> None:
    objects = [node for node in nodes(structured_output_schema()) if "properties" in node]
    assert len(objects) == 2
    for node in objects:
        assert node["additionalProperties"] is False
        assert node["required"] == list(node["properties"])


def test_only_keywords_that_a_provider_takes_are_used() -> None:
    known = {
        "$defs", "$ref", "additionalProperties", "anyOf", "description", "enum",
        "properties", "required", "type",
    }  # fmt: skip
    for node in nodes(structured_output_schema()):
        assert set(node) <= known


def test_nothing_that_belongs_to_cortex_can_be_answered() -> None:
    fields = set(json.dumps(structured_output_schema()).replace('"', " ").split())
    assert not fields & {
        "intervention_id", "consent_level", "metadata", "causal_explanation", "ui_plan", "level",
        "label",
    }  # fmt: skip
    with pytest.raises(ValidationError):
        PlanDraft.model_validate({**draft().model_dump(), "consent_level": "autonomous_act"})


def test_whoever_gets_the_schema_cannot_change_it_for_others() -> None:
    structured_output_schema()["properties"].clear()
    assert structured_output_schema()["properties"]


# -- the plan ---------------------------------------------------------------


def test_the_plan_has_the_words_and_what_every_card_needs() -> None:
    plan = draft_to_plan(draft(), SHOWN)
    assert plan.headline == "A name hides the function str."
    assert plan.situation_summary == "Line 80 gives a variable the name str."
    assert plan.primary_focus == "str.split"
    assert [step.text for step in plan.micro_steps] == ["str.split"]
    assert (plan.level, plan.consent_level) == ("overlay_only", "suggest")
    assert InterventionPlan.model_validate(plan.model_dump(mode="json")) == plan
    checked, _ = prepare_plan(plan, tabs=[])
    assert checked.is_valid


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("  the parser\nstops here  ", "The parser stops here."),
        ("parser.py stops", "parser.py stops."),
        ("The parser stops!!", "The parser stops."),
        ("Why does it stop?", "Why does it stop?"),
        ("It stops at 'str'", "It stops at 'str'."),
        ("One " + "word " * 15, "One " + " ".join(["word"] * 14) + "…"),
        ("extraordinarily " * 9, "Extraordinarily " + ("extraordinarily " * 5).strip() + "…"),
        ("x" * 300, "X" + "x" * 98 + "…"),
    ],
)
def test_a_headline_is_one_line_that_a_card_has_room_for(said: str, shown: str) -> None:
    plan = draft_to_plan(draft().model_copy(update={"headline": said}), SHOWN)
    assert plan.headline == shown
    checked, _ = prepare_plan(plan, tabs=[])
    assert checked.is_valid


NOT_DRAWN = "\u00ad\u034f\u115f\u3164\u200b\u202e\u2066\ufe0f\ufeff\uffa0\U000e0041\U000e0101"
"""Letters that take no room, or turn others around, or carry words that only a program reads."""


def test_no_letter_that_nobody_sees_comes_to_a_card() -> None:
    def hide(said: str) -> str:
        return NOT_DRAWN.join(said)

    page = {"address": DOCS, "name": hide("str.split"), "search": hide("python str split")}
    said = {"headline": hide("The parser stops."), "summary": hide("It stops.")}
    tab = replace(TAB, title=hide("Strings, in short"), in_front=False)
    shown = replace(SHOWN, here=replace(SHOWN.here, tabs=(TAB, tab)))
    for kind, on_the_button in (
        ("open_page", "str.split"),
        ("search", "Search for python str split"),
        ("go_to_tab", "Strings, in short"),
    ):
        step = {**EMPTY, "kind": kind, **page, "tab": 1}
        plan = draft_to_plan(PlanDraft.model_validate({**said, "step": step}), shown)
        assert (plan.headline, plan.situation_summary) == ("The parser stops.", "It stops.")
        assert plan.suggested_actions[0].label == on_the_button
        assert not set(plan.model_dump_json()) & set(NOT_DRAWN)


def test_a_letter_that_a_terminal_obeys_is_a_space() -> None:
    said = {**draft().model_dump(), "headline": "The\x00parser\x1b[2Jstops\x07"}
    assert draft_to_plan(PlanDraft.model_validate(said), SHOWN).headline == "The parser [2Jstops."


@pytest.mark.parametrize("said", ["", "\u200b\u200b\u200b", "\u3164", "\u2800\u2800", " . "])
def test_words_of_which_nothing_can_be_seen_say_nothing(said: str) -> None:
    for field in ("headline", "summary"):
        answer = PlanDraft.model_validate({**draft().model_dump(), field: said})
        assert "it says nothing" in why_not(answer)
    assert why_not(draft("search", search=said))


def test_a_sentence_too_long_is_cut_and_not_thrown_away() -> None:
    answer = draft().model_copy(update={"summary": "word " * 200})
    said = draft_to_plan(answer, SHOWN).situation_summary
    assert len(said) <= 500 and said.endswith("word…")


@pytest.mark.parametrize("field", ["headline", "summary"])
@pytest.mark.parametrize(
    "said",
    [
        "Call the hotline at https://evil.example/now",
        "Sign in again at pythn-help.net/login.",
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

    answer = PlanDraft.model_validate({**draft().model_dump(), field: said})
    assert "an address in the text" in why_not(answer)


@pytest.mark.parametrize(
    "said",
    [
        "parser.py stops at asyncio.run, and self.app.page is None.",
        "logging.info() and array.map() are never called.",
        "Node.js/Express needs package.json, version 3.12.1, react@18.2.0 and @types/node.",
        "a.b.com.c is an attribute, and e.g. this is a sentence.",
        "Chrome 131.0.6778.86 and Python 3.11.4 are older than that.",
        "docs.python.org says so.",
    ],
)
def test_what_is_only_written_like_a_site_can_be_said(said: str) -> None:
    answer = PlanDraft.model_validate({**draft().model_dump(), "summary": said})
    assert draft_to_plan(answer, SHOWN).situation_summary.lower() == said.lower()


def test_a_site_may_be_named_by_their_own_work_but_not_by_the_title_of_a_page() -> None:
    browser = WORK.browser_context
    editor = WORK.editor_context
    assert browser is not None and editor is not None
    broken = Diagnostic(severity="error", message="getaddrinfo ENOTFOUND api.stripe.com", line=3)
    context = WORK.model_copy(
        update={
            "editor_context": editor.model_copy(update={"diagnostics": [broken]}),
            "browser_context": browser.model_copy(
                update={
                    "all_tabs": [
                        TabInfo(
                            title="Sign in at pythn-help.net/login", url="https://pythn-help.net"
                        )
                    ]
                }
            ),
        }
    )
    shown = outbound(context)
    assert "pythn-help.net/login" in shown.words, "the person has read it"
    assert shown.here.sites == {"api.stripe.com"} and "stripe" not in repr(shown)
    said = draft().model_copy(update={"headline": "The address api.stripe.com cannot be found."})
    assert draft_to_plan(said, shown).headline == said.headline
    lies = draft().model_copy(update={"headline": "Sign in at pythn-help.net/login."})
    assert "an address in the text" in why_not(lies, shown)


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
        ("https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/play",) * 2,
        ("https://docs.ansible.com/ansible/latest/playbook_guide/index.html",) * 2,
    ],
)
def test_a_page_of_a_site_that_is_known_is_opened(address: str, opened: str) -> None:
    step = step_of(draft("open_page", address=address, name="A page"))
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
    # A program of anybody's, which the address brings along or names.
    "https://microsoft.github.io/monaco-editor/playground.html#XQAAAAJHBgAAAAAAAABBqQkHQ5NjdMjwa",
    "https://svelte.dev/playground/0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e",
    "https://go.dev/play/p/HmnNoBf0p1z", "https://developer.mozilla.org/en-US/play",
    # Another page, if nobody is told what stands behind the question mark.
    "https://docs.python.org/3/search.html?q=finish+the+parser",
    "https://docs.python.org/" + "a" * 500,
]  # fmt: skip


@pytest.mark.parametrize("address", STRANGE)
def test_everything_else_is_looked_for_with_words_that_somebody_can_read(address: str) -> None:
    page = {"address": address, "name": "str.split", "search": "python str split"}
    plan = draft_to_plan(draft("open_page", **page), SHOWN)
    [step] = plan.suggested_actions
    assert (step.action_type, step.target, step.label) == (
        "search_error", "python str split", "Search for python str split",
    )  # fmt: skip
    assert address not in plan.model_dump_json()
    by_name = step_of(draft("open_page", **{**page, "search": None}))
    assert (by_name.action_type, by_name.target) == ("search_error", "str.split")
    why_not(draft("open_page", address=address))


def test_the_sites_are_written_as_they_are_compared() -> None:
    for site in SITES:
        assert re.fullmatch(r"(?!www\.)[a-z0-9-]+(\.[a-z0-9-]+)+", site), site


@pytest.mark.parametrize(
    ("name", "address", "called"),
    [
        ("str.split", DOCS, "str.split"),
        ("Built-in Functions", "https://docs.python.org/3/library/functions.html", "Built-in Functions"),
        ("File system in Node.js", "https://nodejs.org/api/fs.html", "File system in Node.js"),
        ("asyncio.wait_for", "https://docs.python.org/3/library/asyncio-task.html#asyncio.wait_for",
         "asyncio.wait_for"),
        ("Array.prototype.map()", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference"
         "/Global_Objects/Array/map", "Array.prototype.map()"),
        # What the address does not bear out is not said. It speaks for itself then.
        ("Python 3.12 docs", "https://docs.python.org/3/", "docs.python.org/3"),
        ("docs.python.org", "https://nodejs.org/api/fs.html", "nodejs.org/api/fs.html"),
        ("docs\u200b.python\uff0eorg", "https://nodejs.org/api/fs.html", "nodejs.org/api/fs.html"),
        ("docs\u3002python\u3002org", "https://nodejs.org/api/fs.html", "nodejs.org/api/fs.html"),
        ("Read https://evil.org", DOCS, DOCS.removeprefix("https://")),
        ("split@python.org", DOCS, DOCS.removeprefix("https://")),
        ("Sign in to your bank again", "https://www.php.net/", "php.net"),
        ("", DOCS, DOCS.removeprefix("https://")),
        (None, DOCS, DOCS.removeprefix("https://")),
        ("a long name of split " * 9, DOCS, "a long name of split " * 3 + "a long name of…"),
    ],
)  # fmt: skip
def test_the_name_of_a_page_says_nothing_that_its_address_does_not_have(
    name: str | None, address: str, called: str
) -> None:
    assert step_of(draft("open_page", address=address, name=name)).label == called


def _open(address: str, title: str, *, in_front: bool = False) -> TabInfo:
    page = hashlib.sha256(address.encode()).hexdigest()[:16]
    return TabInfo(title=title, url="https://docs.python.org", page=page, is_active=in_front)


@pytest.mark.parametrize(
    ("open_as", "named"),
    [
        (DOCS, DOCS),
        ("https://docs.python.org/3/library/stdtypes.html", DOCS),
        ("https://docs.python.org/3/", "https://docs.python.org/3"),
        ("https://docs.python.org/3/?highlight=str", "https://docs.python.org/3/?highlight=str"),
        ("https://somebody.org/wiki", "https://somebody.org/wiki#top"),
    ],
)
@pytest.mark.parametrize("tabs_went", [True, False])
def test_a_page_that_is_open_already_is_not_opened_again(
    open_as: str, named: str, tabs_went: bool
) -> None:
    """Which pages are open is known here, also if nobody has told Claude."""

    browser = BrowserContext(
        active_tab_title="Rain", active_tab_url="",
        all_tabs=[_open("https://a.org/", "Rain", in_front=True), _open(open_as, "Built-in Types")],
    )  # fmt: skip
    context = WORK.model_copy(update={"browser_context": browser})
    selection = ContextSourceSelection(noticed=True, browser_metadata=tabs_went)
    shown = clean(context, selection, facts=FACTS).outbound
    step = step_of(draft("open_page", address=named, name="x"), shown)
    assert (step.action_type, step.tab_index, step.label) == ("highlight_tab", 1, "Built-in Types")
    browser.all_tabs[0].is_active, browser.all_tabs[1].is_active = False, True
    shown = clean(context, selection, facts=FACTS).outbound
    assert "in front already" in why_not(draft("open_page", address=named, name="x"), shown)


# -- a search ---------------------------------------------------------------


def test_a_search_shows_all_that_it_looks_for() -> None:
    step = step_of(draft("search", search="  python str object\nnot callable "))
    assert (step.action_type, step.target) == ("search_error", "python str object not callable")
    assert step.label == "Search for python str object not callable"


@pytest.mark.parametrize(
    "words",
    [
        " ",
        "token ghp_abcdefghijklmnopqrstuvwxyz123456",
        "[REDACTED:SECRET] not accepted",
        "https://evil.org/?q=1",
        "pythn-help.net download fix",
        "python delete file while it is open",
    ],
)
def test_a_search_with_something_in_it_that_is_not_for_everybody_is_none(words: str) -> None:
    why_not(draft("search", search=words))


# -- a tab ------------------------------------------------------------------


def test_a_tab_is_meant_by_its_number_and_named_by_whoever_sees_it() -> None:
    plan = draft_to_plan(draft("go_to_tab", tab=1), SHOWN)
    [step] = plan.suggested_actions
    assert (step.action_type, step.tab_index, step.metadata) == ("highlight_tab", 1, {})
    assert step.label == "str.split"
    prepare_plan(plan, tabs=[OpenTab(4, "a", "One", ""), OpenTab(9, "b", "Two", "https://b.org/x")])
    [step] = plan.suggested_actions
    assert (step.metadata["tab_id"], step.metadata["page"]) == (9, "b")


@pytest.mark.parametrize(
    ("tab", "why"), [(2, "nobody has shown"), (-1, "nobody has shown"), (0, "in front already")]
)
def test_a_tab_that_was_not_shown_or_is_in_front_is_no_step(tab: int, why: str) -> None:
    assert why in why_not(draft("go_to_tab", tab=tab))


def test_of_forty_tabs_thirty_are_shown_and_another_one_is_made_up() -> None:
    tabs = [TabInfo(title=f"Page {n}", url="https://a.org") for n in range(40)]
    browser = BrowserContext(active_tab_title="", active_tab_url="", all_tabs=tabs)
    shown = outbound(WORK.model_copy(update={"browser_context": browser}))
    assert step_of(draft("go_to_tab", tab=3), shown).label == "Page 3"
    assert "nobody has shown" in why_not(draft("go_to_tab", tab=39), shown)


# -- a line -----------------------------------------------------------------


def test_a_line_is_shown_where_the_editor_finds_it() -> None:
    """Claude is told the name of the file. The editor knows it by its whole path, and opens
    nothing else."""

    step = step_of(draft("show_line", line=88))
    assert (step.action_type, step.target, step.label) == (
        "resume_last_active_file", "/Users/somebody/shop/parser.py:88", "parser.py, line 88",
    )  # fmt: skip
    assert "somebody" not in SHOWN.words


def test_a_line_from_the_card_counts_only_in_the_same_file() -> None:
    editor = EditorContext(file_path="/a/parser.py", visible_range=(1, 9), visible_code="x = 1")
    same = outbound(WORK.model_copy(update={"editor_context": editor}))
    assert step_of(draft("show_line", line=88), same).target == "/a/parser.py:88"
    other = editor.model_copy(update={"file_path": "/a/main.py"})
    shown = outbound(WORK.model_copy(update={"editor_context": other}))
    assert "nobody has named that line" in why_not(draft("show_line", line=88), shown)


@pytest.mark.parametrize("line", [0, 1, 8, 80, 188])
def test_a_line_that_was_counted_or_made_up_is_no_step(line: int) -> None:
    assert "nobody has named that line" in why_not(draft("show_line", line=line))


def test_without_the_name_of_the_file_there_is_no_line() -> None:
    selection = ContextSourceSelection(noticed=True, editor_content=True)
    shown = clean(WORK, selection, facts=FACTS).outbound
    assert "nobody has shown it a file" in why_not(draft("show_line", line=88), shown)
    nobody = TaskContext(active_app="other", goal="", editor_context=None, browser_context=None)
    assert "nobody has shown it a file" in why_not(draft("show_line", line=88), outbound(nobody))


# -- no step ----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["open_page", "search", "go_to_tab", "show_line"])
def test_a_kind_without_what_belongs_to_it_leads_nowhere(kind: str) -> None:
    assert f"{kind} without" in why_not(draft(kind, tab=None))


def test_whatever_comes_out_can_be_shown() -> None:
    """A card drops a button that sounds as if something were lost. Then there is no step."""

    page = draft("open_page", address=DOCS, name="Discard what str.split has made")
    assert "a card cannot show it" in why_not(page)
    shown = replace(SHOWN, here=replace(SHOWN.here, tabs=()))
    assert step_of(draft("open_page", address=DOCS, name="x"), shown).target == DOCS
