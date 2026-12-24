"""Puts together what goes to Claude. Nothing else decides what may.

There are two kinds of things. What Cortex noticed always goes: the error or the problem, and what
Cortex would do about it. The code in sight goes if somebody lets it: the lines around the error, the
function they are in, and up to three more errors there.

What Cortex says in a request has one line each, and every line of code has its number before it. So
nothing from the screen can pass for something that Cortex has said.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import replace
from typing import Final

from cortex.libs.schemas.context import EditorContext
from cortex.services.llm_engine.facts import Code, Facts, Outbound
from cortex.services.llm_engine.redaction import redact_text
from cortex.services.noticing import file_in

LIST: Final = "2"
"""The revision of all this. Whoever lets something else go than before raises it, and every "Go
ahead" that was said to the list before is over."""
MOST_CODE: Final = 3_000
"""Letters."""
_MOST_ERRORS: Final = 3
_LINE: Final = 600
"""Letters for each thing that Cortex says. An editor cuts an error at 500."""
_IN_SIGHT: Final = 8_000
"""Letters. An editor tells no more, and a secret is looked for in all of them."""

_MADE_UP: Final = Facts(
    "The same error for eight minutes.",
    "report.py, line 41 (Pyright, reportCallIssue): 'dict' object is not callable",
    "open reportCallIssue in the Pyright manual, github.com",
    file="report.py", line=41,
)  # fmt: skip
_CODE_MADE_UP: Final = EditorContext(
    file_path="report.py", visible_range=(38, 41), symbol_at_cursor=None,
    visible_code="sum = {}\nfor name, value in rows:\n    sum[name] = value\nreturn sum(values)",
)  # fmt: skip


def clean(facts: Facts, editor: EditorContext | None, *, code: bool) -> Outbound:
    """A request about this. ``editor`` is what the editor has in front of it, and ``code`` says
    whether the lines around the error may go along."""

    # Another file has nothing to do with it.
    same = editor is not None and facts.file != "" and editor.file_path == facts.file
    there = editor if same and editor is not None and editor.visible_code.strip() else None
    if not code:
        return _put_together(facts, None, "left out")
    return _put_together(facts, there, "none" if there is None else "there")


def example(editor: EditorContext | None, *, code: bool) -> Outbound:
    """One to read for whoever wants to let such ones go. The error in it is made up. The code is what
    is in sight now, or made up as well, so that nobody agrees to something they have not seen the
    like of."""

    if not code:
        return _put_together(_MADE_UP, None, "left out")
    if editor is None or not editor.file_path or not editor.visible_code.strip():
        return _put_together(_MADE_UP, _CODE_MADE_UP, "made up")
    file = file_in(editor)
    question = _MADE_UP.question.replace("report.py, line 41", f"{file.name}, line {file.line}")
    facts = replace(_MADE_UP, question=question, file=file.path, line=file.line)
    return _put_together(facts, editor, "there")


def _put_together(facts: Facts, editor: EditorContext | None, code: Code) -> Outbound:
    said, lines, found = [facts.headline, facts.question, f"Cortex would {facts.step}."], [], 0
    if editor is not None:
        others = [error for error in file_in(editor).faults if error.line != facts.line]
        others.sort(key=lambda error: abs(error.line - facts.line))
        said += [f"Another error in {error.in_full}" for error in others[:_MOST_ERRORS]]
        said.append(_above_the_code(editor.symbol_at_cursor, made_up=code == "made up"))
        whole = redact_text(editor.visible_code.rstrip("\n"), max_chars=_IN_SIGHT)
        found = whole.redactions
        lines = _around(whole.value.split("\n"), editor.visible_range[0], facts.line)
    cleaned = [redact_text(" ".join(line.split()), max_chars=_LINE) for line in said]
    return Outbound(
        f"ask_{secrets.token_urlsafe(32)}",
        "\n".join([*(line.value for line in cleaned), *lines]),
        code,
        found + sum(line.redactions for line in cleaned),
    )


def _above_the_code(inside: str | None, *, made_up: bool) -> str:
    if made_up:
        return "The code in sight. There is none now, so these lines are made up:"
    return f"The code in sight, in {inside}:" if inside else "The code in sight:"


def _around(lines: Sequence[str], first: int, at: int) -> list[str]:
    """As many as may go, the nearest to this one first, and each with its number before it."""

    here, room, taken = min(max(at - first, 0), len(lines) - 1), MOST_CODE, []
    for n in sorted(range(len(lines)), key=lambda n: abs(n - here)):
        room -= len(lines[n])
        if room < 0:
            break
        taken.append(n)
    taken = sorted(taken) or [here]
    width = len(str(first + taken[-1]))
    return [f"{first + n:>{width}}  {lines[n][:MOST_CODE]}".rstrip() for n in taken]


__all__ = ["LIST", "MOST_CODE", "clean", "example"]
