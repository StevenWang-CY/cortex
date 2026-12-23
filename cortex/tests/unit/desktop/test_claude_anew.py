"""Whoever has read a request and asks for it anew need not read all of it again."""

from __future__ import annotations

import pytest

from cortex.apps.desktop_shell.views.claude.anew import compare

BEFORE = "<NOTICED>\nThe same error for eight minutes.\n</NOTICED>\n<CONTEXT>\nFile: parser.py\n</CONTEXT>"


def test_the_same_words_are_said_to_be_the_same() -> None:
    anew = compare(BEFORE, BEFORE)
    assert anew.line == "The same words as before." and not anew.new


@pytest.mark.parametrize(("now", "new", "line"), [
    (BEFORE.replace("eight", "nine"), {1}, "One line is new and stands out."),
    (
        BEFORE.replace("eight", "nine").replace("parser.py", "lexer.py"), {1, 4},
        "Two lines are new and stand out.",
    ),
    (BEFORE.replace("File: parser.py\n", ""), set(), "One line is gone. The others are as you have read them."),
    (
        BEFORE.replace("eight", "nine").replace("File: parser.py\n", ""), {1},
        "One line is new and stands out, and one line is gone.",
    ),
    (BEFORE.replace("<CONTEXT>", "And more.\n<CONTEXT>"), {3}, "One line is new and stands out."),
    ("<CONTEXT>\n</CONTEXT>", set(), "Four lines are gone. The others are as you have read them."),
])
def test_what_is_new_stands_out_and_what_is_gone_is_counted(now: str, new: set[int], line: str) -> None:
    anew = compare(BEFORE, now)
    assert anew.new == new and anew.line == line


def test_in_a_long_request_with_many_empty_lines_only_what_is_new_stands_out() -> None:
    before = "\n".join(f"def f_{n}() -> None:\n    pass\n\n" for n in range(120))
    anew = compare(before, before.replace("f_60(", "g_60("))
    assert anew.new == {240}


def test_every_line_that_was_not_there_is_among_the_new_ones() -> None:
    """Whoever reads only what stands out has read everything that they have not read before."""

    before = [f"line {n}" for n in range(300)]
    now = [line if n % 7 else f"{line}, changed" for n, line in enumerate(before)][5:] + ["one more"]
    anew = compare("\n".join(before), "\n".join(now))
    unread = {at for at, line in enumerate(now) if line not in before}
    assert unread and unread <= anew.new
