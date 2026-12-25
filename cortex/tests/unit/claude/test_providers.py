"""The table of those through whom Claude can be asked, and the settings that choose among them."""

from __future__ import annotations

from datetime import date
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from cortex.libs.config.settings import (
    TERMS,
    CortexConfig,
    LLMConfig,
    LLMPrivacyConfig,
    LogicalModelId,
    ProviderId,
)
from cortex.libs.llm.models import MODELS, Used, cost
from cortex.libs.llm.providers import PROVIDERS, route


def test_every_provider_and_every_model_that_can_be_set_has_its_row() -> None:
    assert list(PROVIDERS) == list(get_args(ProviderId))
    assert [row.id for row in PROVIDERS.values()] == list(PROVIDERS)
    assert list(MODELS) == list(get_args(LogicalModelId))


# -- what holds if nobody says otherwise ------------------------------------


def test_anthropic_itself_comes_first_and_one_good_model_is_asked() -> None:
    for config in (LLMConfig(), CortexConfig().llm):
        way = route(config)
        assert (way.provider.name, way.model) == ("Anthropic", "claude-sonnet-5-6")
        assert not config.privacy.external_transport_enabled
        assert config.privacy.preview_ttl_seconds == 600


def test_whoever_has_chosen_another_one_stays_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEX_LLM__PROVIDER", "bedrock")
    monkeypatch.setenv("CORTEX_LLM__BEDROCK__AWS_REGION", "eu-west-1")
    way = route(CortexConfig().llm)
    assert (way.provider.id, way.region) == ("bedrock", "eu-west-1")


# -- where in the world -----------------------------------------------------

AMAZON, GOOGLE = "Amazon Bedrock", "Google Vertex AI"


@pytest.mark.parametrize(
    ("config", "receiver", "model"),
    [
        ({}, "Anthropic", "claude-sonnet-5-6"),
        (
            {"provider": "bedrock"},
            f"{AMAZON}, in the United States", "us.anthropic.claude-sonnet-5-6",
        ),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "us-west-2"}, "model_default": "claude-haiku-5-5"},
            f"{AMAZON}, in the United States", "us.anthropic.claude-haiku-5-5",
        ),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "ap-northeast-1"}},
            f"{AMAZON}, wherever there is room", "global.anthropic.claude-sonnet-5-6",
        ),
        ({"provider": "vertex"}, f"{GOOGLE}, wherever there is room", "claude-sonnet-5-6"),
        (
            {"provider": "vertex", "google_region": "us", "model_default": "claude-opus-5-6"},
            f"{GOOGLE}, in the United States", "claude-opus-5-6",
        ),
        (
            {"provider": "vertex", "google_region": "eu"},
            f"{GOOGLE}, in the European Union", "claude-sonnet-5-6",
        ),
    ],
)  # fmt: skip
def test_the_person_reads_who_gets_it_and_where_it_is_worked_on(
    config: dict[str, Any], receiver: str, model: str
) -> None:
    asked = LLMConfig(**config)
    assert (route(asked).receiver, route(asked).model_there) == (receiver, model)


def test_a_region_that_is_none_cannot_send_a_key_to_somebody_else() -> None:
    """Capitals and spaces around it say nothing else, and nothing gets in under their cover."""

    for region in (
        "evil.example/", "us-east-2.evil.example#", "us east", "x", "US-EAST-2.EVIL.EXAMPLE/",
        " us-east-2 .evil.example", "us-east-2\n.evil.example", "us-east-2@evil.example",
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            LLMConfig(bedrock={"aws_region": region})  # type: ignore[arg-type]
    for region in ("", " ", "US-EAST-2", " us-east-2\n"):
        assert LLMConfig(bedrock={"aws_region": region}).bedrock.aws_region == "us-east-2"  # type: ignore[arg-type]
    for project in ("a/../../b", "a b", "a?b"):
        with pytest.raises(ValidationError):
            LLMConfig(google_project=project)


# -- older settings ---------------------------------------------------------


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        ("claude-sonnet-5", "claude-sonnet-5-6"),
        ("claude-sonnet-4-6", "claude-sonnet-5-6"),
        ("us.anthropic.claude-sonnet-4-6-v1:0", "claude-sonnet-5-6"),
        ("claude-opus-5", "claude-opus-5-6"),
        ("claude-opus-4-7", "claude-opus-5-6"),
        ("claude-haiku-4-5", "claude-haiku-5-5"),
        ("claude-haiku-4-5@20251001", "claude-haiku-5-5"),
        *((model, model) for model in get_args(LogicalModelId)),
    ],
)
def test_the_name_of_an_older_model_is_read_as_the_newest_of_its_family(
    older: str, newer: str
) -> None:
    assert LLMConfig(model_default=older).model_default == newer  # type: ignore[arg-type]


def test_a_model_of_no_family_is_a_mistake() -> None:
    with pytest.raises(ValidationError, match="model_default"):
        LLMConfig(model_default="gpt-5")  # type: ignore[arg-type]


@pytest.mark.parametrize("written", ["Bedrock", " BEDROCK", "bedrock"])
def test_a_provider_is_known_however_somebody_writes_it(
    written: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Otherwise Anthropic would get what they wanted Amazon to have."""

    assert LLMConfig(provider=written).provider == "bedrock"  # type: ignore[arg-type]
    assert caplog.text == ""


@pytest.mark.parametrize("older", ["azure", "local", "remote", "openai_compat", "AWS Bedrock"])
def test_whoever_has_set_one_that_is_none_hears_who_is_asked_now(
    older: str, caplog: pytest.LogCaptureFixture
) -> None:
    assert LLMConfig(provider=older).provider == "direct"  # type: ignore[arg-type]
    assert "Claude is asked through Anthropic" in caplog.text and older not in caplog.text


def test_nobody_can_set_what_others_have_to_agree_to(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEX_LLM__PRIVACY__REQUIRED_CONSENT_REVISION", "older")
    monkeypatch.setenv("CORTEX_LLM__PRIVACY__CONSENT_REVISION", "older")
    monkeypatch.setenv("CORTEX_LLM__PRIVACY__PLANNER_MODE", "external_redacted")
    monkeypatch.setenv("CORTEX_LLM__PRIVACY__EXTERNAL_CONTEXT_ENABLED", "true")
    privacy = CortexConfig().llm.privacy
    assert privacy.required_consent_revision == TERMS == "context-disclosure-v1"
    assert not privacy.external_transport_enabled
    monkeypatch.setenv("CORTEX_LLM__PRIVACY__CONSENT_REVISION", TERMS)
    assert CortexConfig().llm.privacy.external_transport_enabled


def test_settings_that_are_gone_stop_nothing() -> None:
    older = {
        "max_tokens": 8192, "effort": "medium", "timeout_seconds": 30.0,
        "max_concurrent_requests": 3, "circuit_failure_threshold": 5, "circuit_open_seconds": 30.0,
        "bedrock": {"keychain_service": "somewhere", "keychain_account": "else"},
        "privacy": {"max_pending_previews": 16},
    }  # fmt: skip
    assert LLMConfig.model_validate(older) == LLMConfig()


# -- what it costs ----------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "asked", "answered", "from_cache", "into_cache"),
    [
        ("claude-sonnet-5-6", 2.00, 10.00, 0.10, 2.50),
        ("claude-opus-5-6", 4.00, 20.00, 0.20, 5.00),
        ("claude-haiku-5-5", 0.10, 0.50, 0.01, 0.125),
    ],
)
def test_the_price_of_a_million_tokens_in_dollars(
    model: LogicalModelId, asked: float, answered: float, from_cache: float, into_cache: float
) -> None:
    many = 1_000_000
    assert [
        cost(model, used) / 1e6
        for used in (Used(many, 0), Used(0, many), Used(0, 0, many), Used(0, 0, 0, many))
    ] == [asked, answered, from_cache, into_cache]
    assert cost(model, Used(many, many), share=1.1) / 1e6 == pytest.approx(1.1 * (asked + answered))


def test_a_price_is_rounded_up_and_nothing_costs_nothing() -> None:
    assert cost("claude-haiku-5-5", Used(1, 0)) == 1
    assert cost("claude-haiku-5-5", Used(0, 0)) == 0


# -- how long they keep it --------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "model", "days"),
    [
        ("direct", "claude-sonnet-5-6", 30), ("direct", "claude-opus-5-6", 30),
        ("direct", "claude-haiku-5-5", 30),
        # Both name the models for which they keep anything, and among these it is only the largest.
        ("bedrock", "claude-sonnet-5-6", 0), ("bedrock", "claude-opus-5-6", 30),
        ("bedrock", "claude-haiku-5-5", 0),
        ("vertex", "claude-sonnet-5-6", 0), ("vertex", "claude-opus-5-6", 30),
        ("vertex", "claude-haiku-5-5", 0),
    ],
)  # fmt: skip
def test_how_long_it_is_kept_depends_on_the_provider_and_on_the_model(
    provider: ProviderId, model: LogicalModelId, days: int
) -> None:
    way = route(LLMConfig(provider=provider, model_default=model))
    assert (way.days, way.agreed) == (days, False)
    contract = LLMPrivacyConfig(provider_retention_mode="zero_data_retention_contract")
    by_contract = route(LLMConfig(provider=provider, model_default=model, privacy=contract))
    assert (by_contract.days, by_contract.agreed) == (0, True)


def test_whoever_wants_to_look_for_themselves_finds_it_where_they_say_so() -> None:
    for provider in PROVIDERS.values():
        assert provider.rules.startswith("https://") and "?" not in provider.rules
        assert date.fromisoformat(provider.read_on) >= date(2026, 12, 24)
