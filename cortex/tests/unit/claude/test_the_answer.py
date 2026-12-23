"""What Claude may answer, and what Cortex makes of it: nothing that somebody could not check."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.context import BrowserContext, EditorContext, TabInfo, TaskContext
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.services.intervention_engine.planner import OpenTab, prepare_plan
from cortex.services.llm_engine.addresses import public_page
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


def test_a_sentence_too_long_is_cut_and_not_thrown_away() -> None:
    answer = draft().model_copy(update={"summary": "word " * 200})
    said = draft_to_plan(answer, SHOWN).situation_summary
    assert len(said) <= 500 and said.endswith("word…")


@pytest.mark.parametrize("field", ["headline", "summary"])
def test_the_only_address_on_a_card_is_the_one_of_its_button(field: str) -> None:
    said = "Call the hotline at https://evil.example/now"
    assert "an address in the text" in why_not(draft().model_copy(update={field: said}))


# -- a page -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "opened"),
    [
        (DOCS, DOCS),
        (" https://docs.python.org ", "https://docs.python.org/"),
        ("https://DOCS.Python.org/3/", "https://docs.python.org/3/"),
        ("https://docs.python.org:443/3/", "https://docs.python.org/3/"),
        (
            "https://learn.microsoft.com/en-us/dotnet/api/system.string?view=net-9.0#remarks",
            "https://learn.microsoft.com/en-us/dotnet/api/system.string#remarks",
        ),
        ("https://en.cppreference.com/w/cpp/string", "https://en.cppreference.com/w/cpp/string"),
    ],
)
def test_a_page_on_the_public_web_is_opened(address: str, opened: str) -> None:
    step = step_of(draft("open_page", address=address, name="A page"))
    assert (step.action_type, step.target) == ("open_url", opened)


@pytest.mark.parametrize(
    "address",
    [
        "http://docs.python.org/3/", "ftp://docs.python.org/", "docs.python.org/3/",
        "//docs.python.org/3/", "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x",
        "https://", "https:///etc", "https://user:password@docs.python.org/",
        "https://docs.python.org@evil.org/", "https://user@docs.python.org/",
        "https://localhost/", "https://localhost:9472/", "https://127.0.0.1/", "https://127.1/",
        "https://2130706433/", "https://0x7f.0.0.1/", "https://[::1]/", "https://10.0.0.1/",
        "https://192.168.1.1/admin", "https://169.254.169.254/latest/meta-data",
        "https://127.0.0.1.nip.io/", "https://router/", "https://router.local/", "https://nas.lan/",
        "https://wiki.corp/", "https://build.internal/", "https://printer.home.arpa/",
        "https://mac.localdomain/", "https://a.test/", "https://some.onion/",
        "https://example.com/docs", "https://docs.example.org/", "https://a.example/",
        "https://docs.python.org:8443/", "https://docs.python.org:abc/",
        "https://docs.pythоn.org/3/", "https://xn--pythn-ute.org/",
        "https://docs.python.org\\@evil.org/", "https://docs.python.org/a b",
        "https://docs.python.org/\n", "https://docs.python.org/" + "a" * 500, "https://-a.org/",
        "https://a..org/", "https://" + "a" * 70 + ".org/", "", " ",
    ],
)  # fmt: skip
def test_an_address_that_nobody_could_trust_is_not_opened(address: str) -> None:
    if address == "https://docs.python.org/\n":
        assert public_page(address) == "https://docs.python.org/", "the end of a line is none of it"
        return
    said = why_not(draft("open_page", address=address, name="A page"))
    assert not address.strip() or address.strip() not in said, "it is not repeated"


def test_a_question_mark_cannot_carry_words_away() -> None:
    step = step_of(draft("open_page", address="https://docs.python.org/3/?q=str+%3D+row", name="x"))
    assert step.target == "https://docs.python.org/3/"


@pytest.mark.parametrize(
    ("name", "address", "called"),
    [
        ("str.split", DOCS, "str.split"),
        ("Built-in Functions", "https://docs.python.org/3/library/functions.html", "Built-in Functions"),
        ("File system in Node.js", "https://nodejs.org/api/fs.html", "File system in Node.js"),
        ("asyncio.wait_for", "https://docs.python.org/3/library/asyncio-task.html#asyncio.wait_for",
         "asyncio.wait_for"),
        # What the address does not bear out is not said.
        ("Python 3.12 docs", "https://docs.python.org/3/", "docs.python.org"),
        ("docs.python.org", "https://www.pythondocs.net/", "pythondocs.net"),
        ("Read https://evil.org", DOCS, "docs.python.org"),
        ("help@python.org", DOCS, "docs.python.org"),
        ("", DOCS, "docs.python.org"),
        (None, DOCS, "docs.python.org"),
        ("a long name " * 20, DOCS, ("a long name " * 6).strip() + " a long…"),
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
    assert step.metadata["search_query"] == step.target
    assert step.label == "Search for python str object not callable"


@pytest.mark.parametrize(
    "words",
    [
        " ",
        "token ghp_abcdefghijklmnopqrstuvwxyz123456",
        "[REDACTED:SECRET] not accepted",
        "https://evil.org/?q=1",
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

    page = draft("open_page", address=DOCS, name="Discard your changes")
    assert "a card cannot show it" in why_not(page)
    shown = replace(SHOWN, here=replace(SHOWN.here, tabs=()))
    assert step_of(draft("open_page", address=DOCS, name="x"), shown).target == DOCS
