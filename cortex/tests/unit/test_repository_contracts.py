"""What has to hold between files that nobody writes together."""

from __future__ import annotations

from pathlib import Path

import pytest

from cortex.scripts import verify_repository_contracts
from cortex.scripts.verify_repository_contracts import all_problems


def test_repository_contracts_are_synchronized() -> None:
    problems = all_problems()
    assert problems == [], "\n".join(problems)


def _link_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, markdown: str
) -> list[str]:
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "present.md").write_text("# present\n", encoding="utf-8")
    (tmp_path / "wiki").mkdir(exist_ok=True)
    (tmp_path / "wiki" / "Page.md").write_text(markdown, encoding="utf-8")
    monkeypatch.setattr(verify_repository_contracts, "_ROOT", tmp_path)
    monkeypatch.setattr(
        verify_repository_contracts, "_repository_files", lambda: tuple(tmp_path.rglob("*.md"))
    )
    return verify_repository_contracts.check_local_markdown_links()


@pytest.mark.parametrize(
    "target",
    [
        "https://github.com/StevenWang-CY/cortex/blob/main/docs/present.md",
        "https://github.com/StevenWang-CY/cortex/blob/main/docs/present.md#a-heading",
        "https://github.com/StevenWang-CY/cortex/tree/main/docs",
        "https://github.com/StevenWang-CY/cortex/tree/main/docs/",
    ],
)
def test_a_self_link_to_a_file_in_the_tree_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    assert _link_problems(tmp_path, monkeypatch, f"See [it]({target}).\n") == []


@pytest.mark.parametrize("target", ["../docs/present.md", "../docs", "Page", "/docs/present.md"])
def test_a_local_link_to_a_file_in_the_tree_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    assert _link_problems(tmp_path, monkeypatch, f"See [it]({target}).\n") == []


def test_a_local_link_to_nothing_is_reported_with_its_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "```\n[quoted](gone.md)\n```\n`[quoted](gone.md)`\n[it](gone.md)\n"

    assert _link_problems(tmp_path, monkeypatch, text) == [
        "wiki/Page.md:5: missing local link 'gone.md'"
    ]


def test_a_self_link_to_a_missing_file_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The external link check no longer probes these links (github.com answers
    # CI runners with 503), so the local check is the only one that can fail.
    target = "https://github.com/StevenWang-CY/cortex/blob/main/docs/removed.md"

    problems = _link_problems(tmp_path, monkeypatch, f"See [it]({target}).\n")

    assert problems == [f"wiki/Page.md:1: missing repository link {target!r}"]


@pytest.mark.parametrize(
    "target",
    [
        "https://github.com/someone-else/cortex/blob/main/docs/removed.md",
        "https://github.com/StevenWang-CY/cortex/blob/v0.4.0/docs/removed.md",
        "https://github.com/StevenWang-CY/cortex/releases/latest",
    ],
)
def test_links_that_are_not_self_links_on_main_are_left_to_the_external_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    assert _link_problems(tmp_path, monkeypatch, f"See [it]({target}).\n") == []


def test_the_external_link_check_excludes_exactly_the_locally_checked_self_links() -> None:
    import re
    import tomllib

    config = tomllib.loads(
        (Path(verify_repository_contracts._ROOT) / ".lychee.toml").read_text(encoding="utf-8")
    )
    excludes = [re.compile(pattern) for pattern in config["exclude"]]

    def excluded(url: str) -> bool:
        return any(pattern.search(url) for pattern in excludes)

    for url in (
        "https://github.com/StevenWang-CY/cortex/blob/main/docs/limitations.md",
        "https://github.com/StevenWang-CY/cortex/tree/main/docs",
    ):
        assert excluded(url)
        assert verify_repository_contracts._SELF_LINK_RE.match(url)
    for url in (
        "https://github.com/StevenWang-CY/cortex/releases/latest",
        "https://github.com/StevenWang-CY/cortex/actions/workflows/ci.yml",
        "https://github.com/someone-else/cortex/blob/main/README.md",
    ):
        assert not excluded(url), url


def _names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, page: str) -> list[str]:
    for name in ("cortex/services/parts.py", "cortex/apps/browser_extension/worker/view.ts", "docs/setup.md"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("there")
    (tmp_path / "Makefile").write_text("app: ## start it\n")
    (tmp_path / ".gitignore").write_text("dist/\nCLAUDE.md\n")
    (tmp_path / "docs/page.md").write_text(page)
    monkeypatch.setattr(verify_repository_contracts, "_ROOT", tmp_path)
    monkeypatch.setattr(verify_repository_contracts, "_repository_files", lambda: tuple(
        file for file in tmp_path.rglob("*") if file.is_file() and file.name != "CLAUDE.md"
    ))
    return verify_repository_contracts.check_paths_that_are_named()


@pytest.mark.parametrize("named", [
    "`cortex/services/parts.py`", "`services/parts.py`", "`parts.py`", "`cortex/services/`", "`parts.py::Parts`",
    "`browser_extension/worker/{view,view}.ts`", "`worker/*.ts`", "`dist/Cortex.app`", "`make app`",
    "`python -m cortex.services.parts`", "`application/json`", "`github.com/me/thesis`", "`notes.json`",
    "make sure of it", "`feat/linked-macs`", "`~/Library/Logs/Cortex`",
])  # fmt: skip
def test_what_a_page_names_is_there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str) -> None:
    assert _names(tmp_path, monkeypatch, f"Look at {named}.\n") == []


@pytest.mark.parametrize("named", [
    "`cortex/services/webcam.py`", "`webcam.py`", "`cortex/services/capture_service/`", "`docs/gone.json`",
    "`browser_extension/worker/{view,popup}.ts`", "`make start`", "`python -m cortex.scripts.launcher_agent`",
])  # fmt: skip
def test_a_page_that_names_what_is_gone_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str
) -> None:
    (problem,) = _names(tmp_path, monkeypatch, f"# Page\n\nLook at {named}.\n")
    assert problem.startswith("docs/page.md:3: ")


def test_the_notes_that_git_leaves_out_are_read_as_well(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """They steer an assistant, and nobody else notices when they are out of date."""

    (tmp_path / "CLAUDE.md").write_text("Begin with `controller.py`.\n")
    assert _names(tmp_path, monkeypatch, "") == ["CLAUDE.md:1: 'controller.py' is not there"]
