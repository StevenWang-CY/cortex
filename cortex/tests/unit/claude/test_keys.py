"""What a key looks like, where one is found, and what is never told about it."""

from __future__ import annotations

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.keys import Key, Keys, Pass
from cortex.libs.llm.providers import ANTHROPIC_KEY, BEDROCK_KEY, PROVIDERS
from cortex.libs.utils.secrets import KeychainSilent
from cortex.tests.support.claude import KEY, NoKeychain

LONG_TERM = "ABSK" + "QmVkcm9ja0FQSUtleS1" * 6
FOR_SOME_HOURS = "bedrock-api-key-" + "YmVkcm9jay5hbWF6b25hd3Mu" * 20 + "&Version=1"
MAKE_ONE = "Make an API key for Bedrock."


# -- pasted -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("keys", "pasted", "why"),
    [
        (ANTHROPIC_KEY, KEY, ""),
        (ANTHROPIC_KEY, f"  {KEY}\n", ""),
        (ANTHROPIC_KEY, "sk-ant-admin01-" + "x" * 90, "manages an account. Make one for the API."),
        (
            ANTHROPIC_KEY,
            "sk-ant-oat01-" + "x" * 90,
            "a sign-in and no key. Make a key for the API.",
        ),
        (ANTHROPIC_KEY, LONG_TERM, "from Amazon Bedrock"),
        (ANTHROPIC_KEY, FOR_SOME_HOURS, "from Amazon Bedrock"),
        (ANTHROPIC_KEY, "sk-proj-" + "x" * 90, "A key begins with sk-ant-api."),
        (ANTHROPIC_KEY, "ant-api03-" + "x" * 90, "A key begins with sk-ant-api."),
        (ANTHROPIC_KEY, "sk-ant-api03", "too short"),
        (ANTHROPIC_KEY, f"{KEY[:40]} {KEY[40:]}", "no spaces"),
        (ANTHROPIC_KEY, f"{KEY[:40]}\n{KEY[40:]}", "no spaces"),
        (ANTHROPIC_KEY, "", "no spaces"),
        (BEDROCK_KEY, LONG_TERM, ""),
        (BEDROCK_KEY, FOR_SOME_HOURS, ""),
        (BEDROCK_KEY, "SomethingNewer-" + "x" * 90, ""),
        (BEDROCK_KEY, "AKIAIOSFODNN7EXAMPLE", f"only the name of an access key. {MAKE_ONE}"),
        (BEDROCK_KEY, "ASIAIOSFODNN7EXAMPLE", f"only the name of an access key. {MAKE_ONE}"),
        (
            BEDROCK_KEY,
            "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            f"secret part of an access key. {MAKE_ONE}",
        ),
        (BEDROCK_KEY, KEY, "from Anthropic"),
        (BEDROCK_KEY, "sk-proj-" + "x" * 90, "not from Amazon Bedrock"),
        (BEDROCK_KEY, "AIza" + "x" * 35, "not from Amazon Bedrock"),
        (BEDROCK_KEY, "ABSK", "too short"),
    ],
)
def test_what_cannot_be_a_key_is_told_apart_from_one(keys: Keys, pasted: str, why: str) -> None:
    said = keys.why_not(pasted)
    assert why in said and bool(said) == bool(why)
    assert not said or not pasted.strip() or pasted.strip() not in said, "it is not repeated"


def test_every_provider_says_how_somebody_gets_in() -> None:
    assert {name: row.takes_a_key for name, row in PROVIDERS.items()} == {
        "direct": True, "bedrock": True, "vertex": False,
    }  # fmt: skip
    places = [(keys.service, keys.account, keys.variable) for keys in (ANTHROPIC_KEY, BEDROCK_KEY)]
    assert places == [
        ("cortex.anthropic", "api_key", "ANTHROPIC_API_KEY"),
        ("cortex.bedrock", "bearer_token", "AWS_BEARER_TOKEN_BEDROCK"),
    ]


# -- found ------------------------------------------------------------------


@pytest.fixture
def keychain(monkeypatch: pytest.MonkeyPatch) -> NoKeychain:
    return NoKeychain(monkeypatch)


ON = LLMConfig()


def test_the_key_that_was_given_to_cortex_goes_before_one_in_the_environment(
    keychain: NoKeychain, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ANTHROPIC_KEY.find(ON) is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-from-a-shell")
    assert ANTHROPIC_KEY.find(ON) == Key("sk-ant-api03-from-a-shell", "environment")
    keychain.keep("direct", KEY)
    assert ANTHROPIC_KEY.find(ON) == Key(KEY, "keychain")


def test_a_silent_keychain_is_not_an_empty_one(
    keychain: NoKeychain, monkeypatch: pytest.MonkeyPatch
) -> None:
    keychain.silent = True
    with pytest.raises(KeychainSilent):
        BEDROCK_KEY.find(ON)
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", LONG_TERM)
    assert BEDROCK_KEY.find(ON) == Key(LONG_TERM, "environment"), "that one is there"


def test_whoever_builds_without_a_keychain_is_never_asked_by_it(keychain: NoKeychain) -> None:
    keychain.keep("direct", KEY)
    assert ANTHROPIC_KEY.find(LLMConfig(use_keychain=False)) is None
    assert keychain.asked == 0


@pytest.mark.parametrize("kept", [f"{KEY[:20]}\n{KEY[20:]}", "sk ant", "schlüssel" * 9, "  "])
def test_what_would_break_a_request_is_no_key_and_is_not_repeated(
    keychain: NoKeychain, kept: str, caplog: pytest.LogCaptureFixture
) -> None:
    keychain.keep("direct", kept)
    with caplog.at_level("DEBUG"):
        assert ANTHROPIC_KEY.find(ON) is None
    assert ("cannot be one" in caplog.text) is bool(kept.strip())
    assert not kept.strip() or kept[:12] not in caplog.text


def test_a_key_that_was_kept_with_the_end_of_its_line_works(keychain: NoKeychain) -> None:
    keychain.keep("direct", f"{KEY}\n")
    assert ANTHROPIC_KEY.find(ON) == Key(KEY, "keychain")


def test_nothing_that_prints_an_object_prints_the_key() -> None:
    for shown in (Key(KEY, "keychain"), Pass(KEY, "a-shop"), [Key(KEY, "environment").show()]):
        assert KEY not in f"{shown!r} {shown}"
