"""Settings that no longer exist may still be in somebody's files, and so may values that older
versions took. They stop nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from cortex.libs.config import settings
from cortex.libs.config.settings import CortexConfig, EvalConfig, LLMConfig, StorageConfig
from cortex.services.llm_engine.client import CLAUDE_IS_OFF
from cortex.services.runtime_daemon import CortexDaemon

GONE = {
    # What the camera decided, and the breaks it suggested.
    "CORTEX_STATE__PHYSIOLOGY_WEIGHT": "0.35",
    "CORTEX_INTERVENTION__ENABLE_STRAIN_BREAK_SUGGESTIONS": "true",
    "CORTEX_INTERVENTION__STRAIN_BREAK_THRESHOLD_SECONDS": "600",
    "CORTEX_INTERVENTION__STRAIN_RECOVERY_HALF_LIFE_SECONDS": "600",
    "CORTEX_INTERVENTION__STRAIN_BREAK_DURATION_SECONDS": "180",
    "CORTEX_INTERVENTION__GUIDED_BREAK_AUDIO_MUTE_AFTER_MIC_SECONDS": "300",
    # When an estimate was enough to speak.
    "CORTEX_STATE__ENTRY_THRESHOLD": "0.85",
    "CORTEX_STATE__EXIT_THRESHOLD": "0.7",
    "CORTEX_INTERVENTION__OVERLAY_THRESHOLD": "0.7",
    "CORTEX_INTERVENTION__COMPLEXITY_THRESHOLD": "0.6",
    "CORTEX_INTERVENTION__MAX_DISMISSALS": "3",
    "CORTEX_INTERVENTION__DISMISSAL_MODEL_ENABLED": "true",
    "CORTEX_INTERVENTION__ADAPTIVE_THRESHOLD_MIN": "0.6",
    "CORTEX_INTERVENTION__OSCILLATION_MAX_FLIPS": "6",
    "CORTEX_INTERVENTION__RECEPTIVITY_BLOCK_FULLSCREEN": "true",
    "CORTEX_INTERVENTION__RECEPTIVITY_WORK_HOURS_START": "7",
    "CORTEX_INTERVENTION__QUIET_MODE_MINUTES": "30",
    # Ten minutes are between two suggestions, and a break has one of three answers.
    "CORTEX_INTERVENTION__COOLDOWN_SECONDS": "600",
    "CORTEX_INTERVENTION__ENABLE_FOCUS_BREAK_REMINDERS": "true",
    "CORTEX_INTERVENTION__FOCUS_BREAK_INTERVAL_MINUTES": "50",
    # Another place to keep things in, and how often a session was written there.
    "CORTEX_REDIS__ENABLED": "true",
    "CORTEX_REDIS__HOST": "localhost",
    "CORTEX_REDIS__KEY_PREFIX": "cortex",
    "CORTEX_STORAGE__SESSION_CHECKPOINT_SECONDS": "90",
    "CORTEX_LLM__COST_WARN_USD": "5",
    # What it did then.
    "CORTEX_INTERVENTION__ENABLE_HYPO_RECOVERY_INTERVENTIONS": "true",
    "CORTEX_INTERVENTION__ENABLE_AUTO_DISTRACTION_BLOCK": "true",
    "CORTEX_INTERVENTION__AUTO_DISTRACTION_BLOCK_PRESET": "student",
    "CORTEX_INTERVENTION__ENABLE_OS_NOTIFICATIONS": "true",
    "CORTEX_HANDOVER__LATE_HOUR": "23",
    # One model for each kind of advice, and what to do without any.
    "CORTEX_LLM__MODEL_FAST": "claude-haiku-4-5",
    "CORTEX_LLM__MODEL_DEEP": "claude-opus-5",
    "CORTEX_LLM__CACHE_TTL_SECONDS": "60",
    "CORTEX_LLM__TEMPLATE_TIER_OVERRIDES": '{"debug_error_summary": "deep"}',
    "CORTEX_LLM__FALLBACK_MODE": "rule_based",
    "CORTEX_LLM__PRIVACY__PLANNER_MODE": "no_content",
    # The old camera, what it measured, and how sure that had to be.
    "CORTEX_CAPTURE__DEVICE_ID": "0",
    "CORTEX_CAPTURE__FPS": "30",
    "CORTEX_SIGNAL__RPPG__BACKEND": "pos",
    "CORTEX_SIGNAL__RPPG__WINDOW_SECONDS": "10",
    "CORTEX_SIGNAL__BLINK__EAR_THRESHOLD": "0.2",
    "CORTEX_SIGNAL__POSTURE__HEAD_NECK_SUSTAIN_SECONDS": "60",
    "CORTEX_LANDMARKS__FOREHEAD": "[1, 2]",
    "CORTEX_STATE__EMA_ALPHA": "0.3",
    "CORTEX_STATE__INFERENCE_MODE": "deterministic",
    "CORTEX_TELEMETRY__MOUSE_SAMPLE_HZ": "10",
    # A program that started others, and what only helped while developing.
    "CORTEX_LAUNCHER__USER_COMMAND_ALLOWLIST": '["code"]',
    "CORTEX_DEBUG__CAPTURE": "true",
    "CORTEX_DEBUG__RECORD_FULL_STATE_STREAM": "true",
    "CORTEX_LOGGING__INCLUDE_TIMESTAMP": "true",
    "CORTEX_STORAGE__ANALYTICS_QUEUE_CAPACITY": "4096",
    "CORTEX_STORAGE__FEATURE_RETENTION_DAYS": "30",
    "CORTEX_API__CORS_ALLOW_ORIGINS": '["https://a.org"]',
    "CORTEX_INTERVENTION__BREATHING_PATTERN": "box_4s",
    "CORTEX_INTERVENTION__FOCUS_BREAK_DURATION_SECONDS": "300",
    "CORTEX_EVAL__OUTCOME__COLLECTOR_INTERVAL_SECONDS": "5",
    # Policies that learned while they ran.
    "CORTEX_EVAL__POLICY": "amip",
    "CORTEX_EVAL__DECISION_INTERVAL_SECONDS": "60",
    "CORTEX_EVAL__PRODUCTION__PREFERRED_LOW_FRICTION_ARM": "breath_box",
    "CORTEX_EVAL__OUTCOME__REWARD_VERSION": "helpfulness-v2",
    "CORTEX_EVAL__RESEARCH__MINIMUM_PROBABILITY": "0.1",
    "CORTEX_EVAL__RESEARCH__ONLINE_LEARNING": "false",
    "CORTEX_EVAL__POLICY_DIAGNOSTICS__ENABLED": "true",
}


def _names(value: object, *path: str) -> set[str]:
    """What each setting is called in the environment."""

    if not isinstance(value, dict):
        return {f"CORTEX_{'__'.join(path)}".upper()}
    return {name for key, part in value.items() for name in _names(part, *path, key)}


def test_none_of_them_is_a_setting_any_more() -> None:
    still = set(GONE) & _names(CortexConfig().model_dump())
    assert still == {"CORTEX_EVAL__POLICY", "CORTEX_LLM__PRIVACY__PLANNER_MODE"}, (
        "these two are there, and only their old values are gone"
    )


async def test_cortex_starts_with_an_environment_from_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in GONE.items():
        monkeypatch.setenv(name, value)
    config = CortexConfig(storage=StorageConfig(path=str(tmp_path)))
    assert config.eval.policy == "deterministic"
    assert config.llm.privacy.planner_mode == "no_llm"
    daemon = CortexDaemon(config)
    assert daemon.parts.study is None
    assert daemon.parts.claude.state == CLAUDE_IS_OFF


def test_cortex_starts_with_an_env_file_from_before(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_text("".join(f"{name}={value}\n" for name, value in GONE.items()), encoding="utf-8")
    config = CortexConfig(_env_file=str(file))  # type: ignore[call-arg]
    assert config.intervention.max_interventions_per_hour == 2


def test_cortex_starts_with_a_yaml_file_from_before(monkeypatch: pytest.MonkeyPatch) -> None:
    before = {
        "state": {"physiology_weight": 0.35, "entry_threshold": 0.85, "ema_alpha": 0.2},
        "intervention": {"strain_break_threshold_seconds": 600.0, "undo_minutes": 7},
        "handover": {"late_hour": 23, "hrv_drop_threshold": 0.7},
        "eval": {"production": {"preferred_low_friction_arm": None}, "policy": "greedy"},
    }
    monkeypatch.setattr(settings, "defaults", lambda: before)
    config = CortexConfig()
    assert (config.intervention.undo_minutes, config.eval.policy) == (7, "deterministic")


def _with(folder: Path, name: str, value: str) -> object:
    """What holds if this line is in somebody's file."""

    file = folder / ".env"
    file.write_text(f'{name}="{value}"\n', encoding="utf-8")
    held: object = CortexConfig(_env_file=str(file))  # type: ignore[call-arg]
    for part in name.removeprefix("CORTEX_").lower().split("__"):
        held = getattr(held, part)
    return held


@pytest.mark.parametrize(("name", "value", "holds"), [
    ("CORTEX_LOGGING__LEVEL", "debug", "DEBUG"), ("CORTEX_LOGGING__LEVEL", " Warn ", "WARNING"),
    ("CORTEX_LOGGING__LEVEL", "CRITICAL", "ERROR"), ("CORTEX_LOGGING__FORMAT", "JSON", "json"),
    ("CORTEX_STORAGE__SESSION_RETENTION_DAYS", "36500", 3_650),
    ("CORTEX_STORAGE__ERROR_RETENTION_DAYS", "3651", 3_650),
    ("CORTEX_STORAGE__SESSION_RETENTION_DAYS", "7", 7),
    ("CORTEX_LLM__BEDROCK__AWS_REGION", " US-EAST-1 ", "us-east-1"),
    ("CORTEX_LLM__DAILY_COST_BUDGET_USD", "0", None), ("CORTEX_LLM__DAILY_COST_BUDGET_USD", "0.5", 0.5),
    ("CORTEX_INTERVENTION__MAX_INTERVENTIONS_PER_HOUR", "0", None),
])
def test_a_value_from_before_is_read_as_it_was_meant(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, value: str, holds: object
) -> None:
    assert _with(tmp_path, name, value) == holds and not caplog.messages


@pytest.mark.parametrize(("name", "value", "holds"), [
    ("CORTEX_LOGGING__LEVEL", "loud", "INFO"), ("CORTEX_LOGGING__FORMAT", "pretty", "text"),
    ("CORTEX_STORAGE__SESSION_RETENTION_DAYS", "0", 180), ("CORTEX_STORAGE__SESSION_RETENTION_DAYS", "-1", 180),
    ("CORTEX_STORAGE__ERROR_RETENTION_DAYS", "0", 90), ("CORTEX_LLM__DAILY_COST_BUDGET_USD", "-1", 1.5),
    ("CORTEX_INTERVENTION__MAX_INTERVENTIONS_PER_HOUR", "-1", 2),
])
def test_one_that_says_nothing_counts_as_not_set_and_the_log_names_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, value: str, holds: object
) -> None:
    """Nobody's days are erased, and nothing costs more, because a number might have meant that."""

    assert _with(tmp_path, name, value) == holds
    [line] = caplog.messages
    assert name in line and value not in line


def test_a_policy_nobody_knows_is_a_mistake_and_not_an_old_one() -> None:
    with pytest.raises(ValueError, match="policy"):
        EvalConfig.model_validate({"policy": "determinstic"})
    with pytest.raises(ValueError, match="planner_mode"):
        LLMConfig.model_validate({"privacy": {"planner_mode": "on"}})


async def test_a_desktop_from_before_may_still_send_them(tmp_path: Path) -> None:
    """It hands over everything it has kept, once, whatever became of it."""

    daemon = CortexDaemon(CortexConfig(storage=StorageConfig(path=str(tmp_path))))
    await daemon.parts.load()
    await daemon.parts.settings.take_over(
        {
            "entry_threshold": 0.95,
            "enable_auto_distraction_block": True,
            "auto_distraction_block_preset": "custom",
            "enable_os_notifications": True,
            "llm_planner_mode": "no_content",
            "cooldown_seconds": 90,
            "daily_llm_budget_usd": 3.0,
        }
    )
    assert daemon.parts.settings.now.dollars_a_day == 3.0
    assert daemon.config.llm.privacy.planner_mode == "no_llm"
    assert not hasattr(daemon.config.intervention, "enable_auto_distraction_block")
    assert daemon.parts.claude.state == CLAUDE_IS_OFF
    await daemon.home.database.close()
