"""What a step may not even say: another kind of address, a line break, a tab before the first.

Whether a step leads anywhere at the moment is tested where it is written down, in
``test_plan_draft.py`` and ``test_noticing.py``.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.intervention import SuggestedAction


def test_open_url_rejects_javascript_scheme() -> None:
    with pytest.raises(ValidationError) as exc:
        SuggestedAction(
            action_type="open_url",
            target="javascript:alert(1)",
            label="Open link",
        )
    assert "http or https" in str(exc.value)


def test_open_url_rejects_data_uri() -> None:
    with pytest.raises(ValidationError):
        SuggestedAction(
            action_type="open_url",
            target="data:text/html,<script>alert(1)</script>",
            label="Open link",
        )


def test_open_url_rejects_file_scheme() -> None:
    with pytest.raises(ValidationError):
        SuggestedAction(
            action_type="open_url",
            target="file:///etc/passwd",
            label="Open link",
        )


def test_open_url_rejects_no_hostname() -> None:
    with pytest.raises(ValidationError) as exc:
        SuggestedAction(
            action_type="open_url",
            target="https://",
            label="Open link",
        )
    # Either "hostname" or "http or https" is acceptable depending on parser
    assert "hostname" in str(exc.value) or "http or https" in str(exc.value)


def test_open_url_accepts_https() -> None:
    a = SuggestedAction(
        action_type="open_url",
        target="https://docs.python.org/3/library/asyncio.html",
        label="Open docs",
    )
    assert a.target.startswith("https://")


def test_open_url_accepts_http() -> None:
    SuggestedAction(
        action_type="open_url",
        target="http://localhost:8080",
        label="Open link",
    )


def test_open_url_empty_target_allowed_at_parse_time() -> None:
    """The schema cannot tell whether an address is still to be filled in. Whoever writes
    the step down asks for one."""
    SuggestedAction(
        action_type="open_url",
        target="",
        label="Open something",
    )


def test_search_error_rejects_newlines() -> None:
    with pytest.raises(ValidationError) as exc:
        SuggestedAction(
            action_type="search_error",
            target="TypeError: foo\nrm -rf /",
            label="Search error",
        )
    assert "line breaks" in str(exc.value)


def test_search_error_target_length_cap_200() -> None:
    long_q = "x" * 201
    with pytest.raises(ValidationError) as exc:
        SuggestedAction(
            action_type="search_error",
            target=long_q,
            label="Search error",
        )
    assert "too long" in str(exc.value)


def test_tab_index_negative_rejected() -> None:
    with pytest.raises(ValidationError):
        SuggestedAction(
            action_type="close_tab",
            tab_index=-1,
            label="Close",
        )


def test_tab_index_none_allowed_for_non_tab_actions() -> None:
    SuggestedAction(
        action_type="copy_to_clipboard",
        target="hello",
        label="Copy",
        tab_index=None,
    )


def test_resume_last_active_file_in_action_type_union() -> None:
    """Schema must accept resume_last_active_file with a file_path:line target."""
    action = SuggestedAction(
        action_type="resume_last_active_file",
        target="/home/user/auth.py:67",
        label="Resume auth.py",
    )
    assert action.action_type == "resume_last_active_file"
    assert action.target.endswith(":67")


def test_suggest_movement_break_in_action_type_union() -> None:
    action = SuggestedAction(
        action_type="suggest_movement_break",
        target="2",
        label="2-min stretch",
    )
    assert action.action_type == "suggest_movement_break"


def test_prompt_micro_commit_in_action_type_union() -> None:
    action = SuggestedAction(
        action_type="prompt_micro_commit",
        target="",
        label="Save a checkpoint",
    )
    assert action.action_type == "prompt_micro_commit"


@pytest.mark.parametrize(
    ("kind", "longest"),
    [("resume_last_active_file", 1_024), ("search_error", 200), ("close_tab", 500), ("start_timer", 32)],
)
def test_every_kind_has_its_own_longest_target(kind: str, longest: int) -> None:
    SuggestedAction(action_type=kind, target="x" * longest, label="as long as it may be")
    with pytest.raises(ValidationError, match="target too long"):
        SuggestedAction(action_type=kind, target="x" * (longest + 1), label="too long")


def test_rendered_indices_are_original_and_can_exceed_the_shown_count() -> None:
    """Pin the property the prompt rule got wrong, against the real selector."""
    from cortex.libs.schemas.context import TabInfo, llm_visible_tab_indices

    # Distinct hosts so nothing is deduplicated, and put the high-priority
    # tabs at the END of the list — which is exactly when priority ordering
    # makes the rendered indices non-contiguous.
    tabs = [
        TabInfo(
            title=f"tab {i}",
            url=f"https://host{i}.example/page",
            is_active=(i == 0),
            tab_type="goal_relevant" if i >= 25 else "distraction",
        )
        for i in range(40)
    ]

    shown = llm_visible_tab_indices(tabs)

    assert len(shown) <= 30
    assert max(shown) >= len(shown), (
        "the rendered indices are original, so the largest may exceed the "
        f"number of lines shown: max={max(shown)} count={len(shown)}"
    )
    # Non-contiguous: indices below the maximum were skipped entirely.
    assert set(range(max(shown))) - shown, "expected gaps in the rendered indices"
    # And some in-range index was never rendered, which is what the extra
    # rejection branch exists to catch.
    assert set(range(len(tabs))) - shown
