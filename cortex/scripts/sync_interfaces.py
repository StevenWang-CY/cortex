"""Write the tables of ``docs/interfaces.md``: every message, and everything that can be asked
over HTTP.

Usage::

    python -m cortex.scripts.sync_interfaces           # write
    python -m cortex.scripts.sync_interfaces --check   # fail if a table is out of date

The words are those of the catalogue and of the routes. Who says what is read where it is
decided: in the tables of the daemon, and in the lists of what each program hears.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import inspect
import pkgutil
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from typing import Any, Final

from fastapi.routing import APIRoute
from pydantic import BaseModel

from cortex.libs import schemas
from cortex.libs.schemas import ws_message_types
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway import link_routes, routes, study_routes
from cortex.services.api_gateway.letters import ANYBODY, Letter
from cortex.services.following.letters import AboutFocus
from cortex.services.reception import Reception

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs" / "interfaces.md"
APPS = ROOT / "cortex" / "apps"

Kinds = frozenset[str]
DESKTOP, BROWSER, EDITOR = "desktop", "browser", "editor"
EVERYBODY: Final[Kinds] = frozenset({DESKTOP, BROWSER, EDITOR})
_KIND: Final = {"desktop": DESKTOP, "chrome": BROWSER, "edge": BROWSER, "vscode": EDITOR}

BEFORE: Final[Mapping[MessageType, str]] = {
    MessageType.AUTH: "client → Cortex",
    MessageType.AUTH_PROOF: "Cortex → client, and back",
    MessageType.AUTH_OK: "Cortex → client",
    MessageType.PROTOCOL_ERROR: "Cortex → client",
    MessageType.IDENTIFY: "client → Cortex",
    MessageType.ERROR: "Cortex → client",
}
"""What the server says and hears by itself, before anybody has a table."""
_ANSWER: Final = {"CONTEXT_REQUEST": "CONTEXT_RESPONSE"}
"""A question whose answer has another name. All others come back by the same one."""


# -- who says what ------------------------------------------------------------


class _Anybody:
    """Stands where the daemon would. Nobody is asked anything here: only the table is wanted."""

    def __getattr__(self, name: str) -> Any:
        return self

    def table(self) -> dict[MessageType, Letter[Any]]:
        return {}


def taken() -> dict[MessageType, Letter[Any]]:
    """What clients may say, as the daemon has it."""

    nobody: Any = _Anybody()
    return {**Reception._table(nobody), **AboutFocus.table(nobody)}


def heard() -> dict[MessageType, Kinds]:
    """Who listens to what, as each program has it."""

    browser = _between("browser_extension/worker/routes/frames.ts", "export type Heard =", ";")
    editor = _between("vscode_extension/src/extension.ts", "new Map<MessageType, Route>([", "]);")
    lists = {
        BROWSER: re.findall(r'\|\s*"(\w+)"', browser),
        EDITOR: re.findall(r'\["(\w+)",', editor),
        DESKTOP: list(_letters_of_the_desktop()),
    }
    return {
        about: frozenset(kind for kind, names in lists.items() if about.value in names)
        for about in MessageType
    }


def _between(file: str, begins: str, ends: str) -> str:
    source = (APPS / file).read_text()
    if source.count(begins) != 1:
        raise ValueError(f"{file} has no longer one list that begins with {begins!r}")
    return source.split(begins)[1].split(ends)[0]


def _letters_of_the_desktop() -> Iterator[str]:
    """The keys of ``Presenter.letters``. Nothing of Qt is loaded for that."""

    tree = ast.parse((APPS / "desktop_shell/app/presenter.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.value, ast.Dict):
            if isinstance(node.target, ast.Attribute) and node.target.attr == "letters":
                yield from (key.attr for key in node.value.keys if isinstance(key, ast.Attribute))


def asked() -> set[str]:
    """The questions that the daemon has for clients."""

    pattern = re.compile(r'\.ask\(\s*(?:MessageType\.(\w+)\.value|"(\w+)")')
    services = (ROOT / "cortex" / "services").rglob("*.py")
    return {name for file in services for pair in pattern.findall(file.read_text()) for name in pair if name}


def directions() -> dict[MessageType, str]:
    """From whom to whom. Raises if nobody says something that is in the catalogue."""

    table, listeners, questions = taken(), heard(), asked()
    told = dict(BEFORE)
    for about in MessageType:
        if about in told:
            continue
        letter, to = table.get(about), listeners[about] | _askers(about, table)
        ways = []
        if letter is not None:
            back = ", and back" if letter.answers is about else ""
            ways.append(f"{_who(letter.whose)} → Cortex{back}")
        if to:
            back = ", and back" if about.value in questions - _ANSWER.keys() else ""
            ways.append(f"Cortex → {_named(to)}{back}")
        for question, answer in _ANSWER.items():
            if about.value == answer:
                ways.append(f"{_named(listeners[MessageType(question)])} → Cortex")
        if not ways:
            raise ValueError(f"Nobody says {about.value}, and nobody hears it")
        told[about] = "; ".join(ways)
    # Whoever says it and whoever hears it stay in one line of the table.
    return {about: way.replace(" → ", "\u00a0→\u00a0") for about, way in told.items()}


def _askers(about: MessageType, table: Mapping[MessageType, Letter[Any]]) -> Kinds:
    """Whoever asks gets the answer, and has no list of what comes like that."""

    return frozenset(
        _KIND[kind] for question, letter in table.items()
        if letter.answers is about and question is not about for kind in letter.whose
    )  # fmt: skip


def _who(kinds: Sequence[str]) -> str:
    return "client" if set(kinds) == set(ANYBODY) else _named({_KIND[kind] for kind in kinds})


def _named(kinds: Kinds | set[str]) -> str:
    if kinds == EVERYBODY:
        return "client"
    return ", ".join(kind for kind in (DESKTOP, BROWSER, EDITOR) if kind in kinds)


# -- words --------------------------------------------------------------------


def models() -> dict[str, str]:
    """For each model that crosses the line, the file it is in."""

    found = {}
    for module in pkgutil.iter_modules(schemas.__path__):
        loaded = importlib.import_module(f"cortex.libs.schemas.{module.name}")
        for name, thing in vars(loaded).items():
            if inspect.isclass(thing) and issubclass(thing, BaseModel) and thing.__module__ == loaded.__name__:
                found[name] = f"../cortex/libs/schemas/{module.name}.py"
    return found


def in_markdown(said: str, known: Mapping[str, str]) -> str:
    """A docstring in one line. The first mention of a model leads to its file."""

    text, shown = " ".join(said.split()).replace("|", "&#124;"), set[str]()

    def code(found: re.Match[str]) -> str:
        name = found[1]
        if name not in known or name in shown:
            return f"`{name}`"
        shown.add(name)
        return f"[`{name}`]({known[name]})"

    return re.sub(r"``([^`]+)``", code, text)


def catalogue() -> list[tuple[str, list[tuple[MessageType, str]]]]:
    """The groups of the catalogue as they stand there, and what is said about each message."""

    source = inspect.getsource(ws_message_types)
    headings = {
        number: found[1]
        for number, line in enumerate(source.splitlines(), 1)
        if (found := re.match(r"\s+# -- (.+?) -+$", line))
    }
    groups: list[tuple[str, list[tuple[MessageType, str]]]] = []
    for member, after in pairwise([*_members(source), ast.Pass()]):
        if not isinstance(member, ast.Assign) or not isinstance(name := member.targets[0], ast.Name):
            continue
        if not isinstance(after, ast.Expr) or not isinstance(after.value, ast.Constant):
            raise ValueError(f"Nothing is said about {name.id}")
        heading = headings[max(number for number in headings if number < member.lineno)]
        if not groups or groups[-1][0] != heading:
            groups.append((heading, []))
        groups[-1][1].append((MessageType[name.id], str(after.value.value)))
    return groups


def _members(source: str) -> list[ast.stmt]:
    return next(node.body for node in ast.parse(source).body if isinstance(node, ast.ClassDef))


# -- the tables -----------------------------------------------------------------


def messages() -> str:
    ways, known, parts = directions(), models(), []
    for heading, group in catalogue():
        parts += [f"#### {heading[0].upper()}{heading[1:]}", "", "| Message | Way | What it says |",
                  "| --- | --- | --- |"]  # fmt: skip
        parts += [f"| `{about.value}` | {ways[about]} | {in_markdown(said, known)} |" for about, said in group]
        parts.append("")
    return "\n".join(parts).rstrip()


def over_http() -> str:
    known, rows = models(), ["| Route | What it does |", "| --- | --- |"]
    for module in (routes, link_routes, study_routes):
        routers = [module.health_router, module.router] if module is routes else [module.router]
        asks = [route for router in routers for route in router.routes if isinstance(route, APIRoute)]
        if any(route.endpoint.__doc__ for route in asks):
            rows += [_apart(route, known) for route in asks]
        else:
            rows.append(_together(module, asks, known))
    return "\n".join(rows)


def _apart(route: APIRoute, known: Mapping[str, str]) -> str:
    if not route.endpoint.__doc__:
        raise ValueError(f"Nothing is said about {route.path}")
    methods, about = _methods([route]), in_markdown(route.endpoint.__doc__.split("\n\n")[0], known)
    wants = "".join(f" It wants {in_markdown(f'``{name}``', known)}." for name in _sent(route, known))
    return f"| `{methods} {route.path}` | {about}{wants} |"


def _together(module: ModuleType, asks: Sequence[APIRoute], known: Mapping[str, str]) -> str:
    """One row for routes that say nothing by themselves. Their module does it for them."""

    prefix, about = str(module.router.prefix), str(module.__doc__).split("\n\n")[1]
    ends = ", ".join(f"`{route.path.removeprefix(f'{prefix}/')}`" for route in asks)
    files = {known[name] for route in asks for name in _sent(route, known)}
    wants = ", ".join(f"[`{file.rsplit('/', 1)[-1]}`]({file})" for file in sorted(files))
    return (
        f"| `{_methods(asks)} {prefix}/…` | {in_markdown(about, known)} They end in {ends}, and what"
        f" they want is in {wants}. |"
    )


def _methods(asks: Sequence[APIRoute]) -> str:
    return ", ".join(sorted({method for route in asks for method in route.methods or ()}))


def _sent(route: APIRoute, known: Mapping[str, str]) -> list[str]:
    """The models of what has to be sent."""

    if route.body_field is None:
        return []
    names = re.findall(r"\w+", str(route.body_field.field_info.annotation))
    return [name for name in names if name in known]


TABLES: Final = {"messages": messages, "routes": over_http}


def written_into(page: str) -> str:
    """The page with its tables as they have to be. Raises if one has no place in it."""

    for name, write in TABLES.items():
        begins, ends = f"<!-- {name}: ", f"<!-- end of {name} -->"
        if page.count(begins) != 1 or page.count(ends) != 1:
            raise ValueError(f"{PAGE.name} has no place for the table of {name}")
        above, rest = page.split(begins)
        note, _ = rest.split("\n", 1)
        below = rest.split(ends)[1]
        page = f"{above}{begins}{note}\n{write()}\n{ends}{below}"
    return page


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare")
    check = parser.parse_args(arguments).check
    before = PAGE.read_text()
    after = written_into(before)
    if before == after:
        return 0
    if not check:
        PAGE.write_text(after)
    print(f"{'out of date' if check else 'wrote'}: {PAGE.relative_to(ROOT)}")
    return 1 if check else 0


if __name__ == "__main__":
    sys.exit(main())
