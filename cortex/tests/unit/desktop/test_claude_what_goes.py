"""What may go to Claude, and what a request says that somebody can read."""

from __future__ import annotations

import re
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.claude.what_goes import (
    KINDS,
    LONGEST_NOTE,
    NOTE,
    Choice,
    first_line,
    kind_of,
    read,
    time_left,
)
from cortex.libs.config.settings import ProviderId
from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.privacy import ContextSourceSelection, CurrentContextPreviewRequest
from cortex.scripts.desktop_scenes.claude import WORDS, preview
from cortex.services.llm_engine.catalogue import CONTEXT_FIELD_CATALOG
from cortex.services.llm_engine.cleaning import clean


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
        file_path="/somebody/secret project/parser.py", visible_range=(1, 400), symbol_at_cursor="parse",
        diagnostics=[
            Diagnostic(severity=severity, message=f"{severity} {n}", line=n, column=7, code="E1")
            for n in range(1, 6) for severity in ("error", "warning")
        ],
        visible_code="ж" * 5_000,
    )
    tabs = [
        TabInfo(
            title=f"Page {n}", url=f"https://site{n}.example/a/path?with=more", tab_type="reference",
            topic_hint=f"what was searched {n}",
        )
        for n in range(40)
    ]
    context = TaskContext(
        active_app="vscode", goal="the parser", editor_context=file,
        browser_context=BrowserContext(active_tab_title="", active_tab_url="", all_tabs=tabs),
    )

    def goes(*kinds: str) -> str:
        chosen = ContextSourceSelection.model_validate({kind.id: kind.id in kinds for kind in KINDS})
        return clean(context, chosen).outbound.words

    code = goes("editor_content")
    assert code.count("ж") == 3_000 and "at most 3,000 letters" in says["editor_content"]
    assert len(re.findall(r"error \d", code)) == 3 and "up to three errors" in says["editor_content"]
    assert "warning" not in code and "parser.py" not in code and "parse\n" not in code

    names = goes("editor_metadata")
    assert "File: parser.py" in names and "In: parse" in names and "without its folder" in says["editor_metadata"]
    assert "secret project" not in names and "ж" not in names and "error" not in names
    assert "in line 1:" in goes("editor_metadata", "editor_content") and "line" in says["editor_metadata"]

    open_tabs = goes("browser_metadata")
    assert open_tabs.count("https://site") == 30 and "at most thirty" in says["browser_metadata"]
    assert "what was searched" in open_tabs and "searched for" in says["browser_metadata"]
    assert "path" not in open_tabs and "never the whole address" in says["browser_metadata"].lower()

    front = goes("workspace_aggregates")
    assert "In front: the editor" in front and "parser" not in front
    assert says["workspace_aggregates"].startswith("Only whether")


def test_nothing_may_go_until_somebody_chooses_it() -> None:
    assert Choice().is_empty and Choice(note="  \n").is_empty
    letter = Choice().letter()
    assert not any(letter["selection"].values()) and letter["extra_context"] == ""
    assert set(letter["selection"]) == set(ContextSourceSelection.model_fields)


def test_the_window_sends_which_kinds_and_the_note_and_nothing_it_has_seen() -> None:
    letter = Choice(frozenset({"editor_content"}), f"  why? {'x' * 3000}").letter()
    assert set(letter) == {"selection", "extra_context"}
    assert {name for name, on in letter["selection"].items() if on} == {"editor_content", NOTE}
    assert all(isinstance(on, bool) for on in letter["selection"].values())
    assert letter["extra_context"].startswith("why?") and len(letter["extra_context"]) == LONGEST_NOTE
    CurrentContextPreviewRequest.model_validate(letter)


def test_every_word_is_shown_as_it_would_go() -> None:
    odd = f"{WORDS}\n\n   three spaces, a tab\t, <b>no markup</b>, 中文, and [REDACTED:AWS_KEY]  "
    assert read(preview(odd)).words == odd


def test_it_says_what_became_of_everything_that_was_chosen() -> None:
    became = {kind.name: kind.text for kind in read(preview()).kinds}
    assert became == {
        "What Cortex noticed": "goes", "Your goal": "goes", "Where you are in a file": "goes",
        "Code and errors": "goes, and one secret was taken out", "Open tabs": "there is nothing now",
    }
    payload = preview(kinds=())
    payload["selection"][NOTE] = True
    payload["field_disclosures"] = [{
        "field_path": NOTE, "classification": "workspace_content", "origin": "user",
        "disposition": "redacted", "redaction_count": 2, "value_preview": "",
    }]
    assert [(kind.name, kind.text) for kind in read(payload).kinds] == [
        ("Your note", "goes, and two secrets were taken out")
    ]


@pytest.mark.parametrize(("through", "receiver"), [
    ("direct", "Anthropic"), ("bedrock", "Amazon Bedrock, in the United States"),
    ("vertex", "Google Vertex AI, wherever there is room"),
])
def test_it_names_who_would_get_it_and_that_nothing_has_gone(through: ProviderId, receiver: str) -> None:
    """In the same words as everywhere else. Cortex knows them, and the page only shows them."""

    prepared = read(preview(through=through))
    before, about = first_line(prepared, going=False)
    assert before == "This is what Claude would get." and "nothing has gone yet" in about
    assert about.endswith(f"It would go to {receiver}, and Claude Sonnet 5.6 would read it.")
    assert "Cortex’s own instructions" in about, "they go as well, and are not among the words"
    on_its_way, about = first_line(prepared, going=True)
    assert on_its_way == "This is on its way to Claude." and "nothing has gone" not in about
    assert about.endswith(f"It goes to {receiver}, and Claude Sonnet 5.6 reads it.")


def test_what_is_not_to_be_understood_is_no_request() -> None:
    broken: tuple[dict[str, Any], ...] = (
        {}, {"preview_id": "x"}, {**preview(), "confirmation_phrase": "YES"}
    )
    for payload in broken:
        with pytest.raises(ValueError):
            read(payload)


@pytest.mark.parametrize(("left", "said", "until"), [
    (600_000, "", 60_000), (60_001, "", 60_000),
    (60_000, "Less than a minute is left to send it.", 10_000),
    (10_001, "Less than a minute is left to send it.", 10_000),
    (10_000, "A few seconds are left to send it.", 0), (1, "A few seconds are left to send it.", 0),
])
def test_nobody_is_hurried_before_the_last_minute(left: int, said: str, until: int) -> None:
    """And no seconds are counted: a sentence stands for as long as it is true."""

    assert time_left(left) == (said, left - until)
