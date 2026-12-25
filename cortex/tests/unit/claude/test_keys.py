"""What a key looks like, where one is found, and what is never told about it."""

from __future__ import annotations

from base64 import b64encode

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.keys import Key, Keys, Pass
from cortex.libs.llm.providers import ANTHROPIC_KEY, BEDROCK_KEY, PROVIDERS
from cortex.libs.utils.secrets import KeychainSilent
from cortex.tests.support.claude import KEY, NoKeychain

LONG_TERM = "ABSK" + b64encode(b"BedrockAPIKey-x1y2-at-123456789012:" + b"Zq9/Lm2X" * 8).decode()
FOR_SOME_HOURS = (
    "bedrock-api-key-"
    + b64encode(b"bedrock.amazonaws.com/?Action=CallWithBearerToken" + b"&X-Amz=Zq9" * 60).decode()
)
MAKE_ONE = "Make an API key for Bedrock."
LINE = "a whole line. Paste only what stands behind the “=”."
SHORT_FORM = "the short form from a list of keys"
SOMETHING = "There is something in it that no key has."


# -- pasted -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("pasted", "why"),
    [
        (KEY, ""),
        (f"  {KEY}\n", ""),
        ("", "Nothing was pasted."),
        ("  \n", "Nothing was pasted."),
        ("sk-ant-admin01-" + "x" * 90, "manages an account. Make one for the API."),
        ("sk-ant-oat01-" + "x" * 90, "a sign-in and no key. Make a key for the API."),
        (LONG_TERM, "from Amazon Bedrock"),
        (FOR_SOME_HOURS, "from Amazon Bedrock"),
        ("sk-proj-" + "x" * 90, "A key begins with sk-ant-api."),
        ("ant-api03-" + "x" * 90, "A key begins with sk-ant-api."),
        (KEY.upper(), "A key begins with sk-ant-api."),
        ("sk-ant-api03-Zq9...XyAA", SHORT_FORM),
        ("sk-ant-api03-Zq9…XyAA", SHORT_FORM),
        ("sk-ant-api03", "too short"),
        (KEY[:50], "too short"),
        (KEY + KEY, "more than one key"),
        (f"{KEY[:40]} {KEY[40:]}", "no spaces"),
        (f"{KEY[:40]}\n{KEY[40:]}", "no spaces"),
        (f"Bearer {KEY}", "no spaces"),
        (f"ANTHROPIC_API_KEY={KEY}", LINE),
        (f"export ANTHROPIC_API_KEY={KEY}", LINE),
        ("https://platform.claude.com/keys/api-keys", "an address and no key"),
        (f'"{KEY}"', SOMETHING),
        (f"{KEY},", SOMETHING),
        (f"{KEY[:20]}\u200b{KEY[20:]}", SOMETHING),
        (f"{KEY}\ufeff", SOMETHING),
        (KEY.replace("-", "\u2013"), SOMETHING),
    ],
)
def test_what_cannot_be_a_key_of_anthropic_is_told_apart_from_one(pasted: str, why: str) -> None:
    _is_told(ANTHROPIC_KEY, pasted, why)


@pytest.mark.parametrize(
    ("pasted", "why"),
    [
        (LONG_TERM, ""),
        (FOR_SOME_HOURS, ""),
        ("SomethingNewer-" + "x" * 90, ""),
        ("", "Nothing was pasted."),
        ("AKIAIOSFODNN7EXAMPLE", f"only the name of an access key. {MAKE_ONE}"),
        ("ASIAIOSFODNN7EXAMPLE", f"only the name of an access key. {MAKE_ONE}"),
        ("wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", f"secret part of an access key. {MAKE_ONE}"),
        (KEY, "from Anthropic"),
        ("sk-proj-" + "x" * 90, "not from Amazon Bedrock"),
        ("AIza" + "x" * 35, "not from Amazon Bedrock"),
        ("ghp_" + "x" * 90, "not from Amazon Bedrock"),
        ("github_pat_" + "x" * 90, "not from Amazon Bedrock"),
        ("xoxb-" + "1" * 90, "not from Amazon Bedrock"),
        ("eyJhbGciOi" + "x" * 90, "not from Amazon Bedrock"),
        ("ABSK", "too short"),
        ("correct-horse-battery-staple-9", "too short"),
        (LONG_TERM[:60], "too short"),
        (f"AWS_BEARER_TOKEN_BEDROCK={LONG_TERM}", LINE),
        (
            "https://us-east-1.console.aws.amazon.com/bedrock/home#/api-keys",
            "an address and no key",
        ),
        ("arn:aws:bedrock:us-east-1:123456789012:inference-profile/x", "an address and no key"),
        (f'"{LONG_TERM}"', SOMETHING),
        (f"BedrockAPIKey-x1y2-at-123456789012,{LONG_TERM}", SOMETHING),
        ("/Users/somebody/Downloads/bedrock-long-term-api-key.csv", SOMETHING),
    ],
)
def test_what_cannot_be_a_key_of_amazon_is_told_apart_from_one(pasted: str, why: str) -> None:
    """Amazon cannot be asked about it beforehand. What is something else would go to them with the
    first request."""

    _is_told(BEDROCK_KEY, pasted, why)


def _is_told(keys: Keys, pasted: str, why: str) -> None:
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
    assert ANTHROPIC_KEY.find(ON) == Key("sk-ant-api03-from-a-shell")
    keychain.keep("direct", KEY)
    assert ANTHROPIC_KEY.find(ON) == Key(KEY)


def test_a_silent_keychain_is_not_an_empty_one(
    keychain: NoKeychain, monkeypatch: pytest.MonkeyPatch
) -> None:
    keychain.silent = True
    with pytest.raises(KeychainSilent):
        BEDROCK_KEY.find(ON)
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", LONG_TERM)
    assert BEDROCK_KEY.find(ON) == Key(LONG_TERM), "that one is there"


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
    assert ANTHROPIC_KEY.find(ON) == Key(KEY)


def test_nothing_that_prints_an_object_prints_the_key() -> None:
    for shown in (Key(KEY), Pass(KEY, "a-shop"), [Key(KEY).show()]):
        assert KEY not in f"{shown!r} {shown}"
