"""The tables, and where every number comes from."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import get_args

from cortex.libs.schemas.context import TabInfo
from cortex.services.estimate import hard, is_read, numbers, role_of_page, role_of_program, roles
from cortex.services.estimate.fronts import ABSENCE
from cortex.services.presentation.line import BREAK_MS

ROOT = Path(__file__).parents[4]
FOUND = json.loads((ROOT / "research/focus-and-strain/numbers.json").read_text("utf-8"))
KINDS = (ROOT / "cortex/apps/browser_extension/worker/activity/kinds.ts").read_text("utf-8")


# -- roles ----------------------------------------------------------------------------


def test_every_kind_that_the_browser_tells_has_a_role_and_no_other() -> None:
    told = re.search(r"export type Kind =(.*?);", KINDS, re.DOTALL)
    assert told is not None
    kinds = re.findall(r'"(\w+)"', told[1])
    assert list(roles._KINDS) == sorted(kinds) and len(kinds) == 9
    # And what it tells arrives as that.
    assert set(kinds) <= set(get_args(TabInfo.model_fields["tab_type"].annotation))


def kind_of(address: str) -> str:
    """As the browser's extension has it."""

    rules = re.findall(r'\["(\w+)", /(.+)/\],\n', KINDS)
    assert len(rules) > 9
    where = address.removeprefix("https://")
    return next((kind for kind, fits in rules if re.search(fits.replace(r"\/", "/"), where)), "other")


def test_the_table_has_only_sites_that_the_browser_would_get_wrong() -> None:
    assert kind_of("https://github.com/") == "code_host" and kind_of("https://a.org/") == "other"
    listed = [site for _, sites in roles._SORTED for site in sites.split()]
    assert len(listed) == len(set(listed)) == len(roles._SITES)
    for _, sites in roles._SORTED:
        assert sites.split() == sorted(sites.split())
    for site, role in roles._SITES.items():
        assert roles._KINDS[kind_of(f"https://{site}/")] != role, site


def test_pages() -> None:
    assert role_of_page("documentation", "https://docs.python.org") == "help"
    assert role_of_page("social", "https://slack.com") == "aside"
    assert role_of_page("other", "https://figma.com") == role_of_page("something new") == "work"


def test_a_page_on_this_mac_is_a_tool() -> None:
    for site in ("http://localhost:3000", "http://127.0.0.1:8000", "http://[::1]:8000",
                 "http://0.0.0.0:8000", "http://api.localhost"):
        assert role_of_page("documentation", site) == role_of_page("other", site) == "tool"
    assert role_of_page("other", "https://localhost.example.org") == "work"


def test_mail_news_and_shops_are_asides_and_a_document_that_is_written_there_is_work() -> None:
    for site in ("https://mail.google.com", "https://outlook.office.com", "https://web.whatsapp.com",
                 "https://www.nytimes.com", "https://www.amazon.com", "https://www.bilibili.com"):
        assert role_of_page("other", site) == "aside"
    assert role_of_page("other", "https://console.aws.amazon.com") == "work"
    assert role_of_page("documentation", "https://docs.google.com") == "work"


def test_whoever_looks_things_up_in_chinese_looks_them_up() -> None:
    for site in ("https://www.baidu.com", "https://blog.csdn.net", "https://juejin.cn",
                 "https://gitee.com", "https://www.doubao.com", "https://www.zhihu.com"):
        assert role_of_page("other", site) == "help"
    assert role_of_page("other", "https://tieba.baidu.com") == "aside"


def test_a_name_that_only_ends_like_another_is_another() -> None:
    assert role_of_page("other", "https://notstackoverflow.com") == "work"
    assert role_of_page("other", "https://stackoverflow.com.example.org") == "work"


def test_an_answer_helps_and_a_problem_is_what_somebody_works_on() -> None:
    assert role_of_page("educational", "https://stackoverflow.com") == "help"
    assert role_of_page("educational", "https://unix.stackexchange.com") == "help"
    assert role_of_page("educational", "https://leetcode.com") == "work"


def test_programs() -> None:
    assert role_of_program("com.apple.Terminal") == "tool"
    assert role_of_program("com.apple.finder") == "help"
    for talks in ("com.apple.mail", "com.alibaba.DingTalkMac", "com.tencent.WeWorkMac"):
        assert role_of_program(talks) == "aside"
    assert role_of_program("com.microsoft.VSCode") == role_of_program("nobody.knows.it") == "work"


def test_what_is_read_or_watched() -> None:
    assert is_read("com.apple.Preview") and is_read("com.microsoft.Word")
    assert is_read("com.apple.QuickTimePlayerX") and is_read("com.colliderli.iina")
    for writes in ("com.microsoft.VSCode", "com.apple.Terminal", "com.apple.mail", "nobody.knows.it"):
        assert not is_read(writes)


# -- numbers --------------------------------------------------------------------------


def test_every_number_is_what_the_script_found() -> None:
    measured = {name: getattr(numbers, name) for name in vars(numbers) if name.isupper()}
    assert measured == {"MIDDLE": FOUND["undivided"]["middle"]}


def test_a_number_that_is_only_said_was_found_too() -> None:
    again = FOUND["said"]["hard again"]
    found = [round(100 * share) for share, *_ in (again["within two hours"], again["the next day"])]
    said = re.findall(r"\b(\d+)\b", hard.__doc__ or "")
    assert [int(number) for number in said if number != "100"] == [*found, 25]


def test_the_card_and_the_readme_say_what_was_found() -> None:
    def percent(share: float) -> str:
        return f"{100 * share:.0f}"

    undivided, deep, tasks = (FOUND[name] for name in ("undivided", "deep", "their own tasks"))
    changes = "if only a change of the window shows somebody"
    apart = tasks["tells one from several"]
    best = deep["the quarter of an hour after it is one of their best quarter"]
    known = undivided["goes with how the half hour turned out"]
    says = [
        f"{undivided['middle']:.2f}", f"{undivided[changes]['middle']:.2f}",
        f"{apart['mean']:.2f}, from {min(apart['of each']):.2f} to {max(apart['of each']):.2f} |",
        f"| {tasks['the same with tasks that say nothing']['mean']:.2f} |",
        f"{percent(best['mean'])} %, from {percent(min(best['of each']))} to"
        f" {percent(max(best['of each']))}",
        f"{percent(deep['share of the time']['mean'])} %",
        f"{percent(deep[f'the same {changes}']['mean'])} %",
        *(f"{share:.2f}" for share in known.values()),
    ]
    for page in ("docs/model-cards/focus-and-strain.md", "research/focus-and-strain/README.md"):
        text = " ".join((ROOT / page).read_text("utf-8").split())
        assert not [said for said in says if said not in text], page


def test_it_was_measured_in_data_that_may_be_used_for_this_and_they_are_credited() -> None:
    assert FOUND["undivided"]["data"] == "RLKWiC"
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "https://zenodo.org/records/11059573" in notice and "CC BY 4.0" in notice


def test_a_break_is_as_long_as_the_gap_in_the_line_of_the_day() -> None:
    assert ABSENCE * 1000 == BREAK_MS


# -- what it needs --------------------------------------------------------------------


def test_it_needs_nothing_but_python() -> None:
    """The package itself, and of Cortex only what makes words of numbers."""

    allowed = ("cortex.services.estimate", "cortex.services.presentation.words")
    for path in (ROOT / "cortex/services/estimate").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for_types = {
            inner for node in ast.walk(tree)
            if isinstance(node, ast.If) and getattr(node.test, "id", "") == "TYPE_CHECKING"
            for inner in ast.walk(node)
        }
        for node in ast.walk(tree):
            if node in for_types:
                continue
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            )
            for name in names:
                known = name.split(".")[0] in sys.stdlib_module_names or name.startswith(allowed)
                assert known, f"{path.name} imports {name}"


def test_importing_it_starts_no_thread_and_loads_nothing_large() -> None:
    code = (
        "import sys, threading, cortex.services.estimate; "
        "print(threading.active_count(), len({'numpy', 'asyncio', 'sqlite3'} & set(sys.modules)))"
    )
    run = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30
    )
    assert run.stdout.split() == ["1", "0"], run.stderr
