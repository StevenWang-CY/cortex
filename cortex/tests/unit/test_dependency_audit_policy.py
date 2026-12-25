"""Dependency-audit exceptions are narrow, expiring, and fail closed."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from cortex.scripts.verify_dependency_audit import main

ROOT = Path(__file__).resolve().parents[3]


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _run(
    monkeypatch: object,
    tmp_path: Path,
    *,
    report: dict[str, object],
    exceptions: list[dict[str, object]],
    ecosystem: str = "pnpm",
) -> tuple[int, dict[str, object]]:
    report_path = tmp_path / "audit.json"
    exception_path = tmp_path / "exceptions.json"
    summary_path = tmp_path / "summary.json"
    _write(report_path, report)
    _write(exception_path, {"schema_version": 1, "exceptions": exceptions})
    argv = [
        "verify_dependency_audit",
        "--ecosystem",
        ecosystem,
        "--report",
        str(report_path),
        "--exceptions",
        str(exception_path),
        "--summary-out",
        str(summary_path),
    ]
    monkeypatch.setattr(sys, "argv", argv)  # type: ignore[attr-defined]
    result = main()
    return result, json.loads(summary_path.read_text(encoding="utf-8"))


def _report(*, severity: str = "moderate", path: str = ".>root>unsafe") -> dict[str, object]:
    return {
        "advisories": {
            "1": {
                "github_advisory_id": "GHSA-test",
                "module_name": "unsafe",
                "severity": severity,
                "findings": [{"paths": [path]}],
            }
        },
        "metadata": {"totalDependencies": 2},
    }


def _exception(**updates: object) -> dict[str, object]:
    value: dict[str, object] = {
        "ecosystem": "pnpm",
        "advisory_id": "GHSA-test",
        "package": "unsafe",
        "max_severity": "moderate",
        "path_prefixes": [".>root>unsafe"],
        "expires_on": (datetime.now(UTC).date() + timedelta(days=30)).isoformat(),
        "reason": "The vulnerable parser is unreachable from shipped runtime code.",
        "mitigation": "The release excludes that build-only path and tracks upstream.",
    }
    value.update(updates)
    return value


def test_exact_reviewed_path_is_permitted(monkeypatch: object, tmp_path: Path) -> None:
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(),
        exceptions=[_exception()],
    )
    assert code == 0
    assert summary["status"] == "pass"


def test_pnpm_path_spacing_is_not_dependency_drift(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(path=". > root > unsafe"),
        exceptions=[_exception()],
    )
    assert code == 0
    assert summary["status"] == "pass"


def test_pnpm_resolved_versions_are_not_dependency_drift(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(path=". > root@1.2.3 > unsafe@4.5.6"),
        exceptions=[_exception()],
    )
    assert code == 0
    assert summary["status"] == "pass"


def test_dependency_path_drift_fails(monkeypatch: object, tmp_path: Path) -> None:
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(path=".>new-parent>unsafe"),
        exceptions=[_exception()],
    )
    assert code == 1
    assert any("dependency-path drift" in item for item in summary["problems"])


def test_severity_escalation_fails(monkeypatch: object, tmp_path: Path) -> None:
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(severity="high"),
        exceptions=[_exception()],
    )
    assert code == 1
    assert any("severity escalated" in item for item in summary["problems"])


def test_unreviewed_and_stale_exceptions_both_fail(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    stale = _exception(advisory_id="GHSA-stale")
    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=_report(),
        exceptions=[stale],
    )
    assert code == 1
    assert any("unreviewed" in item for item in summary["problems"])
    assert any("stale exceptions" in item for item in summary["problems"])


@pytest.mark.parametrize(("ecosystem", "report"), [
    # What the two write if the registry does not answer.
    ("pnpm", {"error": {"code": "ECONNREFUSED", "message": "request to the registry failed"}}),
    ("npm", {"message": "request to the registry failed", "error": {"summary": "", "detail": ""}}),
    ("pnpm", {"advisories": {}, "metadata": {"totalDependencies": 0}}),
    ("npm", {"error": {"code": "ENOLOCK", "summary": "This command requires an existing lockfile."}}),
    ("npm", {"vulnerabilities": {}, "metadata": {"dependencies": {"total": 0}}}),
    ("pip", {"dependencies": []}),
    ("pip", {"dependencies": [{"name": "cortex", "skip_reason": "not found on PyPI"}]}),
])  # fmt: skip
def test_an_audit_that_has_looked_at_nothing_is_no_good_news(
    monkeypatch: object, tmp_path: Path, ecosystem: str, report: dict[str, object]
) -> None:
    code, summary = _run(monkeypatch, tmp_path, report=report, exceptions=[], ecosystem=ecosystem)
    assert (code, summary["status"], summary["looked_at"]) == (1, "fail", 0)
    said = str(summary["problems"])
    assert "nobody has looked at any package" in said and json.dumps(report)[:40] in said


@pytest.mark.parametrize(("ecosystem", "report"), [
    ("pnpm", {"advisories": {}, "metadata": {"totalDependencies": 161}}),
    ("npm", {"vulnerabilities": {}, "metadata": {"dependencies": {"prod": 1, "total": 208}}}),
    ("pip", {"dependencies": [{"name": "h11", "version": "0.16.0", "vulns": []}]}),
])  # fmt: skip
def test_one_that_has_found_nothing_is(
    monkeypatch: object, tmp_path: Path, ecosystem: str, report: dict[str, object]
) -> None:
    code, summary = _run(monkeypatch, tmp_path, report=report, exceptions=[], ecosystem=ecosystem)
    assert (code, summary["problems"]) == (0, []) and summary["looked_at"]


def test_reviewed_pip_exception_uses_the_same_fail_closed_policy(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    report: dict[str, object] = {
        "dependencies": [
            {
                "name": "protobuf",
                "version": "4.25.9",
                "vulns": [{"id": "PYSEC-test"}],
            }
        ]
    }
    exception = _exception(
        ecosystem="pip",
        advisory_id="PYSEC-test",
        package="protobuf",
        max_severity="high",
        path_prefixes=["protobuf"],
    )

    code, summary = _run(
        monkeypatch,
        tmp_path,
        report=report,
        exceptions=[exception],
        ecosystem="pip",
    )

    assert code == 0
    assert summary["status"] == "pass"


def test_whatever_is_locked_is_audited_and_kept_new() -> None:
    """A list that nobody looks at grows old, and nobody hears of a hole in it."""

    locks = ["git", "ls-files", "*uv.lock", "*pnpm-lock.yaml", "*package-lock.json"]
    folders = {str(Path(file).parent) for file in _said_by(*locks).split()}
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    in_ci = "\n".join(step.get("run", "") for step in workflow["jobs"]["dependency-audit"]["steps"])
    for said in (in_ci, _said_by("make", "-n", "audit")):
        asked = re.findall(
            r"(?:--dir|--prefix|cd) (\S+) .*?audit --json > \S*?(audit-results/\w+\.json)", said
        )
        # Of Python it is looked at what is installed, so that has no folder.
        assert {folder for folder, _ in asked} == folders - {"cortex"} and "pip-audit" in said
        assert all(f"--report {report} " in said for _, report in asked)
    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))["updates"]
    assert folders <= {one["directory"].strip("/") for one in updates}


def _said_by(*command: str) -> str:
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=30).stdout
