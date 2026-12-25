"""Counts what the study has written down. It claims no effect."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path

from cortex.libs.utils.atomic_write import atomic_write_text
from cortex.services.eval.policy_repository import PolicyRepository


def _day_for_unix_ms(value: int, tz: tzinfo = UTC) -> str:
    return datetime.fromtimestamp(value / 1_000, tz=UTC).astimezone(tz).date().isoformat()


def _validated_day(value: str) -> str:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("day must be a real ISO calendar date") from exc
    if parsed.isoformat() != value:
        raise ValueError("day must use canonical YYYY-MM-DD form")
    return value


async def generate_daily_policy_diagnostics(
    repository: PolicyRepository,
    storage_root: str | Path,
    *,
    day: str | None = None,
    tz: tzinfo | None = None,
) -> Path:
    """Write how complete the records of one day are. ``tz`` says where that day is."""

    zone: tzinfo = tz if tz is not None else UTC
    target_day = (
        _validated_day(day) if day is not None else datetime.now(tz=zone).date().isoformat()
    )
    rows = [
        row
        for row in await repository.export_rows()
        if _day_for_unix_ms(int(row["decision"]["occurred_at_unix_ms"]), zone) == target_day
    ]
    modes = Counter(str(row["decision"].get("policy_mode")) for row in rows)
    arms = Counter(str(row["decision"].get("selected_arm")) for row in rows)
    deliveries = Counter(
        str((row.get("delivery") or {}).get("status") or "missing") for row in rows
    )
    outcomes = Counter(
        str((row.get("outcome") or {}).get("status") or "pending_or_missing") for row in rows
    )
    reward_values = [float(row["reward"]["value"]) for row in rows if row.get("reward")]
    randomized = sum(
        1 for row in rows if row["decision"].get("policy_mode") == "research_randomized"
    )
    ope_eligible = sum(
        1
        for row in rows
        if row["decision"].get("supports_ope") is True
        and isinstance(row["decision"].get("propensities"), dict)
    )
    mean_reward = sum(reward_values) / len(reward_values) if reward_values else None
    lines = [
        f"# Policy diagnostics ({target_day})",
        "",
        "> Descriptive operations report only. It does not estimate a causal effect, "
        "policy value, treatment benefit, or calibrated probability.",
        "",
        "## Lifecycle completeness",
        "",
        f"- Decision points: {len(rows)}",
        f"- Delivery records: {sum(deliveries.values()) - deliveries['missing']}",
        f"- Finalized/censored outcomes: {sum(v for k, v in outcomes.items() if k in {'finalized', 'censored'})}",
        f"- Finalized rewards: {len(reward_values)}",
        f"- Randomized research records: {randomized}",
        f"- Records structurally eligible for OPE input: {ope_eligible}",
        (
            f"- Mean finalized reward (descriptive): {mean_reward:.4f}"
            if mean_reward is not None
            else "- Mean finalized reward (descriptive): n/a"
        ),
        "",
        "## Counts by policy mode",
        "",
        "| Mode | Count |",
        "|---|---:|",
    ]
    lines.extend(f"| {name} | {count} |" for name, count in sorted(modes.items()))
    lines.extend(["", "## Counts by selected arm", "", "| Arm | Count |", "|---|---:|"])
    lines.extend(f"| {name} | {count} |" for name, count in sorted(arms.items()))
    lines.extend(["", "## Delivery status", "", "| Status | Count |", "|---|---:|"])
    lines.extend(f"| {name} | {count} |" for name, count in sorted(deliveries.items()))
    lines.extend(["", "## Outcome status", "", "| Status | Count |", "|---|---:|"])
    lines.extend(f"| {name} | {count} |" for name, count in sorted(outcomes.items()))
    lines.extend(
        [
            "",
            "## Interpretation boundary",
            "",
            "An effect can only be estimated from an export of a finished epoch, made under "
            "its own consent and analysed as was laid down before it began.",
        ]
    )
    reports = Path(storage_root).expanduser().resolve() / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    destination = reports / f"policy_diagnostics_{target_day}.md"
    atomic_write_text(destination, "\n".join(lines) + "\n")
    return destination


__all__ = [
    "generate_daily_policy_diagnostics",
]
