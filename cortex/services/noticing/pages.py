"""Which page explains an error or an algorithm.

Only pages of those who made the tool, and textbooks. A page is named here once
somebody has looked at it; everything else is searched for.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

LONGEST_SEARCH = 120
"""Characters. A search that is a paragraph finds nothing."""


@dataclass(frozen=True, slots=True)
class Reference:
    title: str
    url: str


def page_about_error(source: str, code: str) -> Reference | None:
    """The page about exactly this error, by those who report it."""

    for sources, shape, title, url in _ERRORS:
        found = shape.fullmatch(code) if source.lower() in sources else None
        if found:
            name = found["name"]
            return Reference(title.format(name), url.format(name))
    return None


def page_about_topic(topics: Sequence[str]) -> tuple[str, Reference] | None:
    """The first topic with a page, and that page. The narrow ones come first."""

    asked = {topic.strip().lower() for topic in topics}
    for topic, page in _TOPICS.items():
        if topic.lower() in asked:
            return topic, page
    return None


def search_for(source: str, code: str, message: str) -> str:
    """What to look for, without what only this person's code contains.

    An error with a number is known by that. Otherwise it is looked for in its own
    words, less those in quotes, which are mostly names the person has chosen, and
    never with a path.
    """

    language, prefix = _LANGUAGES.get(source.lower(), (source, ""))
    if _NUMBERED.fullmatch(prefix + code):
        return f"{language} error {prefix}{code}".strip()
    text = _PATH.sub(" ", message.split("\n", 1)[0])
    without = _QUOTED.sub(" ", text)
    text = without if len(without.split()) >= 3 else re.sub(r"[\"'`“”‘’]", " ", text)
    words = f"{language} {text}".split()
    while words and len(" ".join(words)) > LONGEST_SEARCH:
        words.pop()
    return " ".join(words).rstrip(" .,:;")


_NUMBERED = re.compile(r"[A-Z]{1,8}\d{2,6}")
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'|`[^`]*`|“[^”]*”|‘[^’]*’")
_PATH = re.compile(r"(?:file://|[A-Za-z]:\\|(?<![\w.])[~.]{0,2}/)[^\s\"'`]+")

_LANGUAGES: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        "ts": ("TypeScript", "TS"),
        "js": ("JavaScript", "TS"),
        "javascript": ("JavaScript", ""),
        "pylance": ("Python", ""),
        "pyright": ("Python", ""),
        "basedpyright": ("Python", ""),
        "mypy": ("Python mypy", ""),
        "python": ("Python", ""),
        "rustc": ("Rust", ""),
        "rust-analyzer": ("Rust", ""),
        "csharp": ("C#", ""),
        "java": ("Java", ""),
        "kotlin": ("Kotlin", ""),
        "compiler": ("Go", ""),
        "go": ("Go", ""),
        "c/c++": ("C++", ""),
        "clang": ("C++", ""),
        "swiftc": ("Swift", ""),
        "sourcekit": ("Swift", ""),
    }
)
"""By the name a tool gives itself in VS Code: what it is about, and what goes in
front of a bare number."""

_PYRIGHT = "https://github.com/microsoft/pyright/blob/main/docs/configuration.md#{}"
_ERRORS: Sequence[tuple[frozenset[str], re.Pattern[str], str, str]] = (
    (
        frozenset({"rustc", "rust-analyzer"}), re.compile(r"(?P<name>E\d{4})"),
        "{} in the Rust error index", "https://doc.rust-lang.org/error_codes/{}.html",
    ),
    (
        frozenset({"clippy"}), re.compile(r"(?:clippy::)?(?P<name>[a-z_]+)"),
        "{} in the Clippy lints", "https://rust-lang.github.io/rust-clippy/master/index.html#{}",
    ),
    (
        frozenset({"eslint"}), re.compile(r"(?P<name>[a-z]+(?:-[a-z]+)*)"),
        "{} in the ESLint rules", "https://eslint.org/docs/latest/rules/{}",
    ),
    (
        frozenset({"eslint"}), re.compile(r"@typescript-eslint/(?P<name>[a-z]+(?:-[a-z]+)*)"),
        "{} in the typescript-eslint rules", "https://typescript-eslint.io/rules/{}",
    ),
    (
        frozenset({"shellcheck"}), re.compile(r"(?P<name>SC\d{4})"),
        "{} in the ShellCheck wiki", "https://www.shellcheck.net/wiki/{}",
    ),
    (
        frozenset({"pylance", "pyright", "basedpyright"}), re.compile(r"(?P<name>report[A-Za-z]+)"),
        "{} in the Pyright manual", _PYRIGHT,
    ),
    (
        frozenset({"mypy"}),
        re.compile(
            r"(?P<name>arg-type|assignment|attr-defined|call-arg|call-overload|dict-item|index"
            r"|list-item|misc|name-defined|operator|override|return|return-value|type-var"
            r"|typeddict-item|union-attr|valid-type|var-annotated)"
        ),
        "{} in the mypy manual",
        "https://mypy.readthedocs.io/en/stable/error_code_list.html#code-{}",
    ),
    (
        frozenset({"ruff"}), re.compile(r"(?P<name>[A-Z]{1,4}\d{3,4})"),
        "{} in the Ruff rules", "https://docs.astral.sh/ruff/rules/{}/",
    ),
)

_CP = "https://cp-algorithms.com"
_USACO = "https://usaco.guide"
_TOPICS: Mapping[str, Reference] = MappingProxyType(
    {
        "Segment Tree": Reference("Segment tree", f"{_CP}/data_structures/segment_tree.html"),
        "Binary Indexed Tree": Reference("Fenwick tree", f"{_CP}/data_structures/fenwick.html"),
        "Minimum Spanning Tree": Reference("Kruskal's algorithm", f"{_CP}/graph/mst_kruskal.html"),
        "Shortest Path": Reference("Dijkstra's algorithm", f"{_CP}/graph/dijkstra.html"),
        "Topological Sort": Reference("Topological sorting", f"{_CP}/graph/topological-sort.html"),
        "Union Find": Reference("Disjoint set union", f"{_CP}/data_structures/disjoint_set_union.html"),
        "Trie": Reference("Tries and Aho-Corasick", f"{_CP}/string/aho_corasick.html"),
        "String Matching": Reference("Prefix function", f"{_CP}/string/prefix-function.html"),
        "Rolling Hash": Reference("String hashing", f"{_CP}/string/string-hashing.html"),
        "Monotonic Queue": Reference(
            "Minimum stack and minimum queue", f"{_CP}/data_structures/stack_queue_modification.html"
        ),
        "Monotonic Stack": Reference("Stacks", f"{_USACO}/gold/stacks"),
        "Heap (Priority Queue)": Reference("Priority queues", f"{_USACO}/silver/priority-queues"),
        "Sliding Window": Reference("Sliding window", f"{_USACO}/gold/sliding-window"),
        "Binary Search": Reference("Binary search", f"{_CP}/num_methods/binary_search.html"),
        "Two Pointers": Reference("Two pointers", f"{_USACO}/silver/two-pointers"),
        "Prefix Sum": Reference("Prefix sums", f"{_USACO}/silver/prefix-sums"),
        "Dynamic Programming": Reference(
            "Introduction to dynamic programming", f"{_CP}/dynamic_programming/intro-to-dp.html"
        ),
        "Backtracking": Reference("Complete search with recursion", f"{_USACO}/bronze/complete-rec"),
        "Breadth-First Search": Reference("Breadth-first search", f"{_CP}/graph/breadth-first-search.html"),
        "Depth-First Search": Reference("Depth-first search", f"{_CP}/graph/depth-first-search.html"),
        "Bit Manipulation": Reference("Bit manipulation", f"{_CP}/algebra/bit-manipulation.html"),
        "Greedy": Reference("Introduction to greedy algorithms", f"{_USACO}/bronze/intro-greedy"),
        "Graph": Reference("Graph traversal", f"{_USACO}/silver/graph-traversal"),
        "Stack": Reference("Stacks", f"{_USACO}/gold/stacks"),
    }
)
"""By the names LeetCode gives its topics."""
