"""Write ``docs/settings.md`` and ``cortex/.env.example`` from ``CortexConfig``.

Usage::

    python -m cortex.scripts.sync_config_docs --apply   # write
    python -m cortex.scripts.sync_config_docs --check   # fail if one is out of date

In ``.env.example`` every line is a comment, so a copy of it changes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
import types
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from cortex import __version__
from cortex.libs.config.settings import CortexConfig

_ROOT = Path(__file__).resolve().parents[2]
_PROJECT = _ROOT / "cortex"
_DOC_OUT = _ROOT / "docs" / "settings.md"
_ENV_OUT = _PROJECT / ".env.example"


@dataclass(frozen=True)
class ConfigEntry:
    """One leaf in the nested Pydantic configuration tree."""

    path: tuple[str, ...]
    default: Any
    description: str
    may_be: str

    @property
    def yaml_path(self) -> str:
        return ".".join(self.path)

    @property
    def env_name(self) -> str:
        return "CORTEX_" + "__".join(part.upper() for part in self.path)


@dataclass(frozen=True)
class OperationalVariable:
    name: str
    example: str
    purpose: str


OPERATIONAL_VARIABLES: tuple[OperationalVariable, ...] = (
    OperationalVariable(
        "CORTEX_NATIVE_HOST_PYTHON", "/path/to/python3",
        "Which Python runs the program that a browser starts, when Cortex runs from source",
    ),
    OperationalVariable(
        "CORTEX_SIGN_IDENTITY", "Developer ID Application: Example (TEAMID)",
        "The name of the certificate that signs the app. Without one it is signed ad hoc",
    ),
    OperationalVariable(
        "CORTEX_NOTARIZE_PROFILE", "cortex-notary",
        "The profile of `notarytool` in the Keychain. With it the app is notarized",
    ),
    OperationalVariable(
        "CORTEX_NOTARIZE_KEYCHAIN", "/path/to/signing.keychain-db",
        "The Keychain it is in, if that is not the usual one",
    ),
    OperationalVariable(
        "CORTEX_REQUIRE_NOTARIZATION", "1", "The build fails if the app was not signed and notarized",
    ),
    OperationalVariable(
        "CORTEX_ARTIFACT_ARCH", "arm64", "For which processor the finished image has to be",
    ),
    OperationalVariable(
        "CORTEX_RELEASE_EVIDENCE_DIR", "dist/evidence",
        "Where the checksums go, and what each check has said",
    ),
    OperationalVariable(
        "CORTEX_RELEASE_TAG", f"v{__version__}", "The tag that a release is made from",
    ),
    OperationalVariable(
        "CORTEX_SKIP_EXT_BUILD", "0", "With 1 the browser extension is taken as it was built before",
    ),
    OperationalVariable(
        "CORTEX_SKIP_VSCODE_EXT_BUILD", "0", "With 1 the extension for VS Code is, too",
    ),
    OperationalVariable("CORTEX_ROOT", "/path/to/cortex", "Where the source is, for PyInstaller"),
)  # fmt: skip

SECRET_VARIABLES: tuple[OperationalVariable, ...] = (
    OperationalVariable("ANTHROPIC_API_KEY", "", "A key from Anthropic"),
    OperationalVariable("AWS_BEARER_TOKEN_BEDROCK", "", "A key for Amazon Bedrock"),
    OperationalVariable(
        "GOOGLE_APPLICATION_CREDENTIALS", "/path/to/credentials.json",
        "The file with a sign-in at Google, if it is not where `gcloud` puts it",
    ),
)  # fmt: skip

SECTIONS: Mapping[str, str] = MappingProxyType(
    {
        "llm": "Claude", "intervention": "Suggestions", "api": "The two ports",
        "storage": "What is kept", "link": "Linked Macs", "logging": "The log", "eval": "A study",
    }
)  # fmt: skip
"""What each part of ``CortexConfig`` is called on the page."""


def _nested_model(annotation: Any) -> type[BaseModel] | None:
    candidates = (annotation,) if get_origin(annotation) is None else get_args(annotation)
    for candidate in candidates:
        if isinstance(candidate, type) and issubclass(candidate, BaseModel):
            return candidate
    return None


def _default(field: FieldInfo) -> Any:
    value = field.get_default(call_default_factory=True)
    return None if value is PydanticUndefined else value


def _limits(field: FieldInfo) -> dict[str, Any]:
    """The bounds of a number. A pattern says nothing to a person, and is not told."""

    return {
        name: value
        for metadata in field.metadata
        for name in ("ge", "le")
        if (value := getattr(metadata, name, None)) is not None
    }


def _what_it_may_be(annotation: Any, limits: Mapping[str, Any]) -> str:
    """In words, or nothing if there is nothing to say about it."""

    choices = [value for value in _parts(annotation) if get_origin(value) is Literal]
    if choices:
        return f"One of {', '.join(f'`{value}`' for value in get_args(choices[0]))}."
    if not {int, float} & set(_parts(annotation)):
        return ""
    match limits:
        case {"ge": least, "le": most} if most < 2**31:
            return f"From {least:,} to {most:,}."
        case {"ge": least} if least > 0:
            return f"At least {least:,}."
    return ""


def _parts(annotation: Any) -> tuple[Any, ...]:
    return get_args(annotation) if get_origin(annotation) in (Union, types.UnionType) else (annotation,)


def config_entries() -> tuple[ConfigEntry, ...]:
    """Return every leaf without instantiating ``BaseSettings`` or reading env."""

    entries: list[ConfigEntry] = []

    def visit(model: type[BaseModel], prefix: tuple[str, ...]) -> None:
        for name, field in model.model_fields.items():
            annotation = field.annotation
            nested = _nested_model(annotation)
            if nested is not None:
                visit(nested, (*prefix, name))
                continue
            entries.append(
                ConfigEntry(
                    path=(*prefix, name),
                    default=_default(field),
                    description=(field.description or "").strip(),
                    may_be=_what_it_may_be(annotation, _limits(field)),
                )
            )

    visit(CortexConfig, ())
    return tuple(entries)


def canonical_env_names() -> frozenset[str]:
    return frozenset(entry.env_name for entry in config_entries())


def canonical_yaml_paths() -> frozenset[str]:
    return frozenset(entry.yaml_path for entry in config_entries())


def operational_env_names() -> frozenset[str]:
    return frozenset(item.name for item in (*OPERATIONAL_VARIABLES, *SECRET_VARIABLES))


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


def _env_default(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(_jsonable(value), separators=(",", ":"), sort_keys=True)
    return str(_jsonable(value))


_PAGE = """\
# Settings

<!-- Written by `python -m cortex.scripts.sync_config_docs --apply`. Do not edit it by hand. -->

What you can choose in the window of Cortex needs none of this. Here is what lies below that, for
whoever runs Cortex from source, builds it, or looks for a mistake.

A setting is an environment variable, or a line in a file:

```sh
CORTEX_INTERVENTION__UNDO_MINUTES=10
```

The app reads `~/Library/Application Support/Cortex/.env`. From source, Cortex reads `.env` and then
`.env.local` in the folder in which it is started. A variable goes before the files, and what somebody
has chosen in the window goes before both. All of it is read once, at the start.
[`cortex/.env.example`](../cortex/.env.example) has every line, ready to be copied.
"""
_BUILDS = """\
## Building it

These are not for Cortex itself, but for the scripts that build it. What a release needs is in
[Releases](release.md).
"""
_KEYS = """\
## Keys

A key for Claude belongs into the Keychain, and Settings, *Claude*, puts it there. For whoever develops,
one in the environment counts as well, if there is none in the Keychain. Never write one into a file that
Git sees.
"""


def render_page() -> str:
    parts = [_PAGE]
    for section, entries in groupby(config_entries(), key=lambda entry: entry.path[0]):
        parts.append(f"## {SECTIONS[section]}\n\n{_table(list(entries))}")
    parts += [f"{_BUILDS}\n{_variables(OPERATIONAL_VARIABLES)}", f"{_KEYS}\n{_variables(SECRET_VARIABLES)}"]
    return "\n".join(parts)


def _table(entries: Sequence[ConfigEntry]) -> str:
    rows = ["| Setting | Without it | What it is |", "| --- | --- | --- |"]
    rows += [f"| `{entry.env_name}` | {_without_it(entry)} | {_told(entry)} |" for entry in entries]
    return "\n".join(rows) + "\n"


def _without_it(entry: ConfigEntry) -> str:
    """The default, unless it is a whole sentence. That stands beside it."""

    default = _env_default(entry.default)
    return f"`{default}`" if default and not _is_a_sentence(default) else ""


def _told(entry: ConfigEntry) -> str:
    if not entry.description:
        raise ValueError(f"Nothing is said about {entry.yaml_path}")
    default = _env_default(entry.default)
    also = f"“{default}”" if _is_a_sentence(default) else ""
    return " ".join(part for part in (f"{entry.description}.", entry.may_be, also) if part).replace("|", "&#124;")


def _is_a_sentence(default: str) -> bool:
    return default.count(" ") > 5


def _variables(variables: Sequence[OperationalVariable]) -> str:
    rows = ["| Variable | What it is |", "| --- | --- |"]
    return "\n".join([*rows, *(f"| `{item.name}` | {item.purpose}. |" for item in variables)]) + "\n"


def render_env_example() -> str:
    lines = [
        "# Every setting, with what holds without it. Written by",
        "# python -m cortex.scripts.sync_config_docs --apply. Copy it to .env, and take the # away",
        "# before what is to be different. What each of them means is in docs/settings.md.",
        "",
    ]
    for section, entries in groupby(config_entries(), key=lambda entry: entry.path[0]):
        lines += [f"# -- {SECTIONS[section]}"]
        lines += [f"# {entry.env_name}={_env_default(entry.default)}" for entry in entries]
        lines.append("")
    lines.append("# -- Building it")
    lines += [f"# {item.name}={item.example}" for item in OPERATIONAL_VARIABLES]
    lines += ["", "# -- Keys. They belong into the Keychain, and never into Git"]
    lines += [f"# {item.name}={item.example}" for item in SECRET_VARIABLES]
    return "\n".join(lines) + "\n"


def expected_surfaces() -> dict[Path, str]:
    return {_DOC_OUT: render_page(), _ENV_OUT: render_env_example()}


def check() -> list[str]:
    problems: list[str] = []
    for path, expected in expected_surfaces().items():
        actual = path.read_text(encoding="utf-8") if path.exists() else ""
        if actual != expected:
            problems.append(f"{path.relative_to(_ROOT)} is stale")
    return problems


def apply() -> None:
    for path, expected in expected_surfaces().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(expected, encoding="utf-8")
        print(f"updated {path.relative_to(_ROOT)}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if args.apply:
        apply()
    problems = check()
    if problems:
        print("configuration documentation FAILED:", file=sys.stderr)
        for problem in problems:
            print(f" - {problem}", file=sys.stderr)
        print("run: python -m cortex.scripts.sync_config_docs --apply", file=sys.stderr)
        return 1
    print(f"configuration surfaces are synchronized ({len(config_entries())} settings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
