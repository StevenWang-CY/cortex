"""What has to hold between files that nobody writes together.

Links and names lead to files, every setting and every message is used by something, and the
workflows use the versions the repository names. Files that a program wrote are the
business of ``cortex.scripts.generated``.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tokenize
import tomllib
from fnmatch import fnmatch
from io import StringIO
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

import yaml

from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts import sync_config_docs

_ROOT = Path(__file__).resolve().parents[2]
_PROJECT = _ROOT / "cortex"
_MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\((?P<target><[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)")
# Links from the published wiki (a separate repository) to this repository's
# own files must be absolute.  They are checked here against the checked-out
# tree, the exact commit under test, and excluded from the external link
# check (``.lychee.toml``): github.com answers that check from CI runners with
# HTTP 503 for hours at a time, and a live check can only see a link broken by
# a commit after that commit reaches main.
_SELF_LINK_RE = re.compile(
    r"^https://github\.com/StevenWang-CY/cortex/(?:blob|tree)/main/(?P<path>[^?#]+)"
)
_ENV_ASSIGNMENT_RE = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=", re.MULTILINE)


def _repository_files() -> tuple[Path, ...]:
    """What a checkout holds, and what is new and not ignored."""

    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=_ROOT,
        check=True,
        capture_output=True,
    )
    files = (_ROOT / item.decode("utf-8") for item in result.stdout.split(b"\0") if item)
    return tuple(file for file in files if file.exists())


def _repository_markdown() -> tuple[Path, ...]:
    return tuple(file for file in _repository_files() if file.suffix == ".md")


def _without_code(text: str) -> str:
    """Blank what is quoted, and keep every line where it was."""

    text = re.sub(
        r"^\s*(```|~~~).*?^\s*\1\s*$",
        lambda match: "\n" * match.group(0).count("\n"),
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    return re.sub(r"`[^`\n]+`", lambda match: " " * len(match.group(0)), text)


def check_local_markdown_links() -> list[str]:
    """Every link to a file of this repository leads to one that a checkout has."""

    there = set(_repository_files())
    there |= {folder for file in there for folder in file.parents}
    problems: list[str] = []
    for document in _repository_markdown():
        text = _without_code(document.read_text(encoding="utf-8"))
        for match in _MARKDOWN_LINK_RE.finditer(text):
            raw = match.group("target").strip("<>")
            self_link = _SELF_LINK_RE.match(raw)
            parts = urlsplit(raw)
            if self_link is not None:
                target = "/" + unquote(self_link.group("path")).rstrip("/")
            elif parts.scheme or parts.netloc or raw.startswith(("#", "mailto:")):
                continue
            else:
                target = unquote(parts.path)
            if not target:
                continue
            file = Path(
                os.path.normpath(
                    _ROOT / target.lstrip("/") if target.startswith("/") else document.parent / target
                )
            )
            # Pages of the wiki name each other without the ending.
            if file in there or (not file.suffix and file.with_suffix(".md") in there):
                continue
            line = text.count("\n", 0, match.start()) + 1
            kind = "repository link" if self_link is not None else "local link"
            problems.append(f"{document.relative_to(_ROOT)}:{line}: missing {kind} {raw!r}")
    return problems


_OF_THE_PAST = ("CHANGELOG.md", "docs/adr/", "docs/release/", "docs/implementation-")
"""These say how it was when they were written, and are not rewritten."""
_FILE = r"[\w@*{},-][\w@*{},.-]*\.(?:py|tsx?|m?js|sh|css|spec|plist|c)"
_DATA = r"\.?[\w@*{},.-]+\.(?:json|ya?ml|toml|md|html|sql)"
"""A name without a folder may be that of a file somebody makes, if it holds data."""
_OUTER = r"cortex|packages|relay|specs|contracts|site|research|docs|wiki|\.github|\w+_extension|desktop_shell"
_INNER = r"application|apps|libs|link|scripts|services|storage|tests"
"""Below ``cortex/``. `application/json` is no folder, so one of these ends with a slash."""
_NAMED_FILE_RE = re.compile(
    rf"(?:\.?[\w@-][\w.@*{{}},-]*/)*{_FILE}|(?:\.?[\w@-][\w.@*{{}},-]*/)+{_DATA}"
    rf"|(?:{_OUTER})/[\w.@/*{{}},-]*|(?:{_INNER})/(?:[\w.@*{{}},-]+/)*"
)


def _documents_with_paths() -> tuple[Path, ...]:
    """Those that say how it is now, and the notes that somebody keeps beside a checkout for
    their assistant. Git does not know these, and nobody else notices when they are out of date."""

    known = [
        file for file in _repository_markdown()
        if not file.relative_to(_ROOT).as_posix().startswith(_OF_THE_PAST)
    ]  # fmt: skip
    return (*known, *(notes for notes in (_ROOT / "CLAUDE.md",) if notes.is_file() and notes not in known))


def _in_every_way(name: str) -> list[str]:
    """``a/{b,c}.py`` as the two files it stands for."""

    found = re.search(r"\{([^{}]*)\}", name)
    if found is None:
        return [name]
    return [
        way for part in found.group(1).split(",")
        for way in _in_every_way(name[: found.start()] + part + name[found.end() :])
    ]  # fmt: skip


def check_paths_that_are_named() -> list[str]:
    """Every file, folder, module and target of make that a document names is there."""

    files = {file.relative_to(_ROOT).as_posix() for file in _repository_files()}
    there = files | {
        folder.as_posix() for file in files for folder in PurePosixPath(file).parents
    }
    # What git leaves out, a build or a person makes: it need not be there.
    made = [line.strip().strip("/") for line in _ignored() if line.strip() and line[0] not in "#!"]
    targets = set(re.findall(r"^([\w-]+):", (_ROOT / "Makefile").read_text(encoding="utf-8"), re.MULTILINE))

    def is_there(name: str) -> bool:
        plain = name.split("::", 1)[0].strip("/")
        if any(plain == one or f"/{one}/" in f"/{plain}/" for one in made):
            return True
        if "*" in plain:
            return any(fnmatch(file, f"*{plain}") for file in there)
        return plain in there or any(file.endswith(f"/{plain}") for file in there)

    problems: list[str] = []
    for document in _documents_with_paths():
        lines = document.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            missing = [
                name for quoted in re.findall(r"`([^`\n]+)`", line)
                if _NAMED_FILE_RE.fullmatch(quoted.split("::", 1)[0])
                for name in _in_every_way(quoted) if not is_there(name)
            ]  # fmt: skip
            missing += [
                f"python -m {name}" for name in re.findall(r"python3? -m (cortex[\w.]*)", line)
                if not is_there(f"{name.replace('.', '/')}.py") and not is_there(name.replace(".", "/"))
            ]  # fmt: skip
            missing += [
                f"make {name}" for name in re.findall(r"(?:^|`)make ([a-z][\w-]*)", line)
                if name not in targets
            ]  # fmt: skip
            where = document.relative_to(_ROOT)
            problems += [f"{where}:{number}: {name!r} is not there" for name in missing]
    return problems


def _ignored() -> list[str]:
    ignored = _ROOT / ".gitignore"
    return ignored.read_text(encoding="utf-8").splitlines() if ignored.is_file() else []


def _flatten_yaml(value: object, prefix: tuple[str, ...] = ()) -> set[str]:
    if not isinstance(value, dict):
        return {".".join(prefix)}
    paths: set[str] = set()
    for key, nested in value.items():
        paths.update(_flatten_yaml(nested, (*prefix, str(key))))
    return paths


def check_configuration_contract() -> list[str]:
    problems: list[str] = []
    defaults_path = _PROJECT / "libs" / "config" / "defaults.yaml"
    raw_defaults = yaml.safe_load(defaults_path.read_text(encoding="utf-8")) or {}
    unknown_defaults = sorted(
        _flatten_yaml(raw_defaults) - set(sync_config_docs.canonical_yaml_paths())
    )
    problems.extend(f"defaults.yaml has unknown setting {path}" for path in unknown_defaults)

    env_text = (_PROJECT / ".env.example").read_text(encoding="utf-8")
    documented = set(_ENV_ASSIGNMENT_RE.findall(env_text))
    allowed = set(sync_config_docs.canonical_env_names()) | set(
        sync_config_docs.operational_env_names()
    )
    problems.extend(
        f".env.example has unknown variable {name}" for name in sorted(documented - allowed)
    )
    missing = sorted(set(sync_config_docs.canonical_env_names()) - documented)
    problems.extend(f".env.example omits runtime setting {name}" for name in missing)

    # This is deliberately a conservative reachability check, not a proof of
    # runtime control flow. A leaf must at least be named outside the model
    # declaration/tests/generated surfaces; otherwise it cannot influence the
    # application and belongs in a migration decoder rather than public config.
    setting_declaration = _PROJECT / "libs" / "config" / "settings.py"
    production_text = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore")
        for path in _production_sources()
        if path != setting_declaration
    )
    for entry in sync_config_docs.config_entries():
        leaf = entry.path[-1]
        if re.search(rf"\b{re.escape(leaf)}\b", production_text) is None:
            problems.append(f"runtime setting {entry.yaml_path} has no production reference")
    return problems


def _production_sources() -> tuple[Path, ...]:
    roots = (
        _PROJECT / "application",
        _PROJECT / "apps",
        _PROJECT / "libs",
        _PROJECT / "link",
        _PROJECT / "services",
        _PROJECT / "scripts",
        _PROJECT / "storage",
    )
    files: list[Path] = []
    for root in roots:
        for path in root.rglob("*"):
            if path.suffix not in {".py", ".ts", ".tsx"}:
                continue
            relative_parts = path.relative_to(_PROJECT).parts
            if any(
                part
                in {"tests", "test", "__tests__", "generated", "node_modules", ".plasmo", "build"}
                for part in relative_parts
            ):
                continue
            if path == _PROJECT / "libs" / "schemas" / "ws_message_types.py":
                continue
            files.append(path)
    return tuple(files)


def _python_symbols(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    try:
        without_comments = tokenize.untokenize(
            token
            for token in tokenize.generate_tokens(StringIO(text).readline)
            if token.type != tokenize.COMMENT
        )
        tree = ast.parse(without_comments)
    except (SyntaxError, tokenize.TokenError):
        return set()
    symbols: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "MessageType"
        ):
            symbols.add(node.attr)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            symbols.add(node.value)
    return symbols


def _typescript_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", text)


def check_live_message_catalog() -> list[str]:
    python_symbols: set[str] = set()
    typescript = ""
    for path in _production_sources():
        if path.suffix == ".py":
            python_symbols.update(_python_symbols(path))
        else:
            typescript += "\n" + _typescript_text(path)
    problems: list[str] = []
    for member in MessageType:
        quoted = re.search(rf"(?P<quote>['\"]){re.escape(member.value)}(?P=quote)", typescript)
        if (
            member.name not in python_symbols
            and member.value not in python_symbols
            and quoted is None
        ):
            problems.append(f"MessageType.{member.name} has no production producer or consumer")
    return problems


def check_workflow_action_pins() -> list[str]:
    """Require immutable commit refs for every third-party workflow action."""

    problems: list[str] = []
    for workflow in sorted((_ROOT / ".github" / "workflows").glob("*.yml")):
        for line_number, line in enumerate(
            workflow.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            match = re.search(r"\buses:\s*([^\s#]+)", line)
            if match is None:
                continue
            action = match.group(1)
            if action.startswith("./"):
                continue
            _separator, _at, reference = action.rpartition("@")
            if re.fullmatch(r"[0-9a-f]{40}", reference) is None:
                problems.append(
                    f"{workflow.relative_to(_ROOT)}:{line_number}: "
                    f"workflow action is not commit-pinned: {action}"
                )
    return problems


def _dependency_audit_calls_missing_summary(run_block: str) -> tuple[int, ...]:
    """Return one-based verifier calls that lack their own summary argument."""

    verifier_segments = run_block.split("verify_dependency_audit.py")[1:]
    return tuple(
        call_number
        for call_number, verifier_segment in enumerate(verifier_segments, start=1)
        if "--summary-out" not in verifier_segment
    )


def check_toolchain_pins() -> list[str]:
    """Keep release and CI runtimes aligned with repository-owned pins."""

    problems: list[str] = []
    python_version = (_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    if re.fullmatch(r"\d+\.\d+\.\d+", python_version) is None:
        problems.append(".python-version must pin an exact semantic version")
    node_version = (_ROOT / ".node-version").read_text(encoding="utf-8").strip()
    if re.fullmatch(r"\d+\.\d+\.\d+", node_version) is None:
        problems.append(".node-version must pin an exact semantic version")
    browser_manifest = json.loads(
        (_PROJECT / "apps" / "browser_extension" / "package.json").read_text(encoding="utf-8")
    )
    package_manager = str(browser_manifest.get("packageManager") or "")
    match = re.fullmatch(r"pnpm@(\d+\.\d+\.\d+)", package_manager)
    if match is None:
        problems.append("browser package.json must pin packageManager to exact pnpm")
        pnpm_version = ""
    else:
        pnpm_version = match.group(1)
    with (_PROJECT / "pyproject.toml").open("rb") as handle:
        project_metadata = tomllib.load(handle)
    uv_config = project_metadata.get("tool", {}).get("uv", {})
    uv_required = str(uv_config.get("required-version", ""))
    uv_version = uv_required.removeprefix("==")
    if not uv_required.startswith("=="):
        problems.append("tool.uv.required-version must be an exact == pin")
    required_environments = set(uv_config.get("required-environments", []))
    expected_macos_environments = {
        "sys_platform == 'darwin' and platform_machine == 'arm64'",
        "sys_platform == 'darwin' and platform_machine == 'x86_64'",
    }
    if required_environments != expected_macos_environments:
        problems.append("tool.uv.required-environments must cover exact macOS arm64/x86_64 wheels")
    workflow_payloads: dict[str, dict[str, Any]] = {}
    for workflow in sorted((_ROOT / ".github" / "workflows").glob("*.yml")):
        workflow_text = workflow.read_text(encoding="utf-8")
        payload = yaml.safe_load(workflow_text) or {}
        workflow_payloads[workflow.name] = payload
        environment = payload.get("env", {}) if isinstance(payload, dict) else {}
        expected = {
            "PYTHON_PRIMARY": python_version,
            "NODE_VERSION": node_version,
            "PNPM_VERSION": pnpm_version,
            "UV_VERSION": uv_version,
        }
        for key, value in expected.items():
            if environment.get(key) != value:
                problems.append(f"{workflow.relative_to(_ROOT)} env.{key} must equal {value!r}")
        if "pnpm/action-setup@" in workflow_text:
            problems.append(f"{workflow.relative_to(_ROOT)} must not use the pnpm v6 version shim")
        for job_name, job in payload.get("jobs", {}).items():
            steps = job.get("steps", []) if isinstance(job, dict) else []
            run_blocks = [str(step.get("run") or "") for step in steps if isinstance(step, dict)]
            for block in run_blocks:
                for call_number in _dependency_audit_calls_missing_summary(block):
                    problems.append(
                        f"{workflow.relative_to(_ROOT)} job {job_name} dependency-audit "
                        f"verifier call {call_number} lacks required --summary-out"
                    )
            invokes_pnpm = any(
                re.search(r"(^|\s)pnpm(?:\s|$)", block, re.MULTILINE) for block in run_blocks
            )
            activates_exact_pnpm = any(
                'corepack prepare "pnpm@${PNPM_VERSION}" --activate' in block
                and 'test "$(pnpm --version)" = "${PNPM_VERSION}"' in block
                for block in run_blocks
            )
            if invokes_pnpm and not activates_exact_pnpm:
                problems.append(
                    f"{workflow.relative_to(_ROOT)} job {job_name} invokes pnpm "
                    "without exact Corepack activation"
                )

    matrix_jobs = (("ci.yml", "python"), ("release.yml", "build-dmg"))
    matrices: list[list[dict[str, Any]]] = []
    for workflow_name, job_name in matrix_jobs:
        job = workflow_payloads.get(workflow_name, {}).get("jobs", {}).get(job_name, {})
        if job.get("env", {}).get("UV_PYTHON") != "${{ matrix.python }}":
            problems.append(
                f"{workflow_name} job {job_name} must export UV_PYTHON from matrix.python"
            )
        include = job.get("strategy", {}).get("matrix", {}).get("include", [])
        if not isinstance(include, list) or not include:
            problems.append(f"{workflow_name} job {job_name} lacks a Python matrix")
            continue
        rows = [row for row in include if isinstance(row, dict)]
        matrices.append(rows)
        for row in rows:
            version = str(row.get("python") or "")
            if re.fullmatch(r"\d+\.\d+\.\d+", version) is None:
                problems.append(f"{workflow_name} job {job_name} has non-exact Python {version!r}")
        audit_run = "\n".join(
            str(step.get("run") or "")
            for step in job.get("steps", [])
            if isinstance(step, dict)
            and step.get("name") == "Audit the resolved architecture-specific Python graph"
        )
        required_audit_fragments = (
            "pip-audit",
            "--format json",
            "verify_dependency_audit.py",
            "python-intel-audit-exceptions.json",
            '[[ "${{ matrix.arch }}" == "x86_64" ]]',
        )
        if any(fragment not in audit_run for fragment in required_audit_fragments):
            problems.append(
                f"{workflow_name} job {job_name} must enforce the "
                "architecture-scoped Python audit policy"
            )
    if len(matrices) == len(matrix_jobs) and matrices[0] != matrices[1]:
        problems.append("CI and release Python architecture matrices must be identical")
    if matrices and not any(row.get("python") == python_version for row in matrices[0]):
        problems.append("CI Python matrix must include the .python-version primary")
    return problems


def all_problems() -> list[str]:
    return [
        *check_local_markdown_links(),
        *check_paths_that_are_named(),
        *check_configuration_contract(),
        *check_live_message_catalog(),
        *check_workflow_action_pins(),
        *check_toolchain_pins(),
    ]


def main() -> int:
    problems = all_problems()
    for problem in problems:
        print(problem, file=sys.stderr)
    if not problems:
        print("Links, settings, messages, pins and dependencies agree.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
