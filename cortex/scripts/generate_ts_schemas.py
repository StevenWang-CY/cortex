"""The types of what crosses the wire, for TypeScript.

A message is defined by a model in ``cortex/libs/schemas``. The browser and the editor
compile against what is written here, so a field that gets another name in Python is a
mistake there before anybody runs it.

    python -m cortex.scripts.generate_ts_schemas           # write it
    python -m cortex.scripts.generate_ts_schemas --check   # say what is out of date

``json2ts`` translates. It comes with the packages of the browser extension.
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, create_model

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "cortex/apps/shared/src/generated/cortex_schemas.d.ts"
JSON2TS = ROOT / "cortex/apps/browser_extension/node_modules/.bin/json2ts"

WIRE = (
    "activity",
    "context",
    "intervention",
    "intervention_transaction",
    "leetcode",
    "native_messaging",
    "protocol",
    "views",
    "ws_message",
    "ws_message_types",
)
"""The modules whose models a browser or an editor sends or gets. What they refer to
comes along."""

HEADER = """\
// Written by a program from the models in cortex/libs/schemas. Do not edit it:
//
//     python -m cortex.scripts.generate_ts_schemas

"""
ALL = "EveryModel"
"""Refers to all of them, so that one schema holds them. It is taken out again."""


def models() -> dict[str, type[BaseModel]]:
    """Every model that one of these modules defines, by name."""

    found: dict[str, type[BaseModel]] = {}
    for name in WIRE:
        module = importlib.import_module(f"cortex.libs.schemas.{name}")
        for thing in vars(module).values():
            if (
                isinstance(thing, type)
                and issubclass(thing, BaseModel)
                and thing.__module__ == module.__name__
            ):
                if thing.__name__ in found:
                    raise ValueError(f"{thing.__name__} is there twice")
                found[thing.__name__] = thing
    return dict(sorted(found.items()))


def schema() -> dict[str, Any]:
    """One JSON schema with a definition for each model."""

    fields: dict[str, Any] = {name: (model, ...) for name, model in models().items()}
    together = create_model(ALL, **fields)
    whole: dict[str, Any] = together.model_json_schema(mode="serialization")
    for definition in whole["$defs"].values():
        if definition.get("type") == "object":
            # What a model does not name is dropped or refused, unless it says otherwise.
            definition.setdefault("additionalProperties", False)
        for field in definition.get("properties", {}).values():
            field.pop("title", None)  # Each would become a type of its own.
    tidy: dict[str, Any] = _tuples(whole)
    return tidy


def _tuples(node: Any) -> Any:
    """Write tuples as JSON schema did before 2020. ``json2ts`` knows no other way."""

    if isinstance(node, list):
        return [_tuples(item) for item in node]
    if not isinstance(node, dict):
        return node
    node = {key: _tuples(value) for key, value in node.items()}
    if "prefixItems" in node:
        node["items"] = node.pop("prefixItems")
        node["additionalItems"] = False
    return node


def generate() -> str:
    if not JSON2TS.exists():
        raise SystemExit("json2ts is missing. `make setup` installs it.")
    done = subprocess.run(
        [str(JSON2TS), "--bannerComment", ""],
        input=json.dumps(schema()), capture_output=True, text=True, check=False,
    )
    if done.returncode:
        raise SystemExit(f"json2ts failed:\n{done.stderr}")
    body, count = re.subn(rf"^export interface {ALL} \{{\n.*?^\}}\n", "", done.stdout, flags=re.M | re.S)
    if count != 1:
        raise SystemExit("json2ts wrote something else than expected.")
    return HEADER + body.lstrip("\n")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--check", action="store_true", help="write nothing")
    check = parser.parse_args(arguments).check
    fresh = generate()
    there = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if fresh == there:
        return 0
    if not check:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(fresh, encoding="utf-8")
        print(f"wrote {OUTPUT.relative_to(ROOT)}")
        return 0
    sys.stdout.writelines(
        difflib.unified_diff(
            there.splitlines(keepends=True), fresh.splitlines(keepends=True), "there", "should be"
        )
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
