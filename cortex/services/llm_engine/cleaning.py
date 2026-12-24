"""Makes what may go to Claude out of what is there and what the person has selected.

Everything that is sent comes out of :func:`clean`, and so does the list that says what became
of every field. Both are made in one go, so that the list is about these very words.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.privacy import ContextFieldDisclosure, ContextSourceSelection
from cortex.services.llm_engine.addresses import sites_in
from cortex.services.llm_engine.catalogue import CONTEXT_FIELD_CATALOG, ContextFieldPolicy
from cortex.services.llm_engine.facts import Facts, Here, OpenTab, Outbound
from cortex.services.llm_engine.prompts import words_for
from cortex.services.llm_engine.redaction import (
    RedactedText,
    minimise_file_path,
    minimise_url,
    redact_text,
)

_MOST_TABS = 200


@dataclass(frozen=True, slots=True)
class Cleaned:
    """What would be sent, and what became of every field."""

    outbound: Outbound
    disclosures: tuple[ContextFieldDisclosure, ...]
    redaction_count: int


def clean(
    context: TaskContext,
    selection: ContextSourceSelection,
    *,
    facts: Facts | None = None,
    note: str = "",
) -> Cleaned:
    ledger = _Ledger()
    noticed = _facts(facts, ledger) if facts and selection.noticed else None
    app = context.active_app if selection.workspace_aggregates else "other"
    if selection.workspace_aggregates:
        ledger.note("active_app", app)
    goal = (
        ledger.text("goal", context.goal, max_chars=300)
        if selection.user_goal and context.goal
        else ""
    )
    own_words = (
        ledger.text("extra_context", note, max_chars=2_000)
        if selection.extra_context and note
        else ""
    )
    editor, browser = context.editor_context, context.browser_context
    cleaned = TaskContext(
        active_app=app,
        goal=goal,
        editor_context=_editor(editor, selection, ledger) if editor else None,
        browser_context=(
            _browser(browser, ledger) if browser and selection.browser_metadata else None
        ),
    )
    work = cleaned.model_copy(update={"browser_context": None})
    here = Here(
        file=editor.file_path if editor else "",
        tabs=tuple(
            OpenTab(tab.page, tab.title, tab.is_active)
            for tab in (browser.all_tabs if browser else ())
        ),
        sites=sites_in(words_for(noticed, work, own_words)),
    )
    return Cleaned(
        Outbound(
            words_for(noticed, cleaned, own_words), cleaned, here, facts.rule if facts else ""
        ),
        ledger.disclosures(selection),
        sum(ledger.redactions.values()),
    )


def _facts(facts: Facts, ledger: _Ledger) -> Facts:
    return Facts(
        headline=ledger.text("noticed", facts.headline, max_chars=200),
        summary=ledger.text("noticed", facts.summary, max_chars=300),
        reasons=tuple(
            ledger.text("noticed", reason, max_chars=300) for reason in facts.reasons[:5]
        ),
    )


def _editor(
    editor: EditorContext, selection: ContextSourceSelection, ledger: _Ledger
) -> EditorContext | None:
    names, content = selection.editor_metadata, selection.editor_content
    if not names and not content:
        return None
    errors = [found for found in editor.diagnostics if found.severity == "error"][:3]
    if errors and content:
        ledger.note("editor_context.diagnostics[].severity", "error")
        if names:
            ledger.note("editor_context.diagnostics[].line", "numbers")
    return EditorContext(
        file_path=ledger.path("editor_context.file_path", editor.file_path) if names else "",
        visible_range=(1, 1),
        symbol_at_cursor=(
            ledger.text("editor_context.symbol_at_cursor", editor.symbol_at_cursor, max_chars=160)
            if names and editor.symbol_at_cursor
            else None
        ),
        diagnostics=[
            Diagnostic(
                severity="error",
                message=ledger.text(
                    "editor_context.diagnostics[].message", found.message, max_chars=300
                ),
                line=found.line if names else 1,
                column=0,
                source=None,
                code=None,
            )
            for found in (errors if content else ())
        ],
        visible_code=(
            ledger.text("editor_context.visible_code", editor.visible_code, max_chars=3_000)
            if content
            else ""
        ),
    )


def _browser(browser: BrowserContext, ledger: _Ledger) -> BrowserContext:
    tabs = "browser_context.all_tabs[]"
    ledger.note(f"{tabs}.tab_type", "bounded enum")
    ledger.note(f"{tabs}.is_active", "boolean")
    return BrowserContext(
        active_tab_title=ledger.text(
            "browser_context.active_tab_title", browser.active_tab_title, max_chars=160
        ),
        active_tab_url="",
        all_tabs=[
            TabInfo(
                tab_id=-1,
                page="",
                title=ledger.text(f"{tabs}.title", tab.title, max_chars=160),
                url=ledger.site(f"{tabs}.url", tab.url),
                tab_type=tab.tab_type,
                is_active=tab.is_active,
                topic_hint=ledger.text(f"{tabs}.topic_hint", tab.topic_hint, max_chars=120),
                last_activated_ago_seconds=None,
            )
            for tab in browser.all_tabs[:_MOST_TABS]
        ],
    )


class _Ledger:
    """Notes what of each field was let through."""

    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self.redactions: Counter[str] = Counter()

    def note(self, path: str, value: Any) -> None:
        self.values[path] = value

    def text(self, path: str, value: str, *, max_chars: int) -> str:
        return self._keep(path, redact_text(value, max_chars=max_chars))

    def path(self, path: str, value: str) -> str:
        return self._keep(path, minimise_file_path(value))

    def site(self, path: str, value: str) -> str:
        return self._keep(path, minimise_url(value))

    def _keep(self, path: str, cleaned: RedactedText) -> str:
        self.values[path] = cleaned.value
        self.redactions[path] += cleaned.redactions
        return cleaned.value

    def disclosures(self, selection: ContextSourceSelection) -> tuple[ContextFieldDisclosure, ...]:
        """For every field in the catalogue, whether it goes, and if not, why."""

        return tuple(
            ContextFieldDisclosure(
                field_path=path,
                classification=policy.classification,
                origin=policy.origin,
                disposition=(
                    "omitted"
                    if path not in self.values
                    else "redacted"
                    if self.redactions[path]
                    else "included"
                ),
                redaction_count=self.redactions[path],
                value_preview=(
                    str(self.values[path])[:512]
                    if path in self.values
                    else _why_omitted(policy, selection)
                ),
            )
            for path, policy in CONTEXT_FIELD_CATALOG.items()
        )


def _why_omitted(policy: ContextFieldPolicy, selection: ContextSourceSelection) -> str:
    if policy.selection_key is None:
        return "never sent"
    return "source unavailable" if getattr(selection, policy.selection_key) else "not selected"


__all__ = ["Cleaned", "clean"]
