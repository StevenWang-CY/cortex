"""What there is to say about what opens Claude: a key, a sign-in, a region."""

from __future__ import annotations

import pytest

from cortex.apps.desktop_shell.views.claude.model import (
    FIRST,
    KEYCHAIN_SILENT,
    NO_KEY,
    PROVIDERS,
    REGIONS,
    TERMS,
    Provider,
    about_the_key,
    dollars,
    not_a_key,
    provider_of,
    region,
    whose,
)
from cortex.libs.config.settings import US_EAST, LLMConfig, LLMPrivacyConfig
from cortex.libs.schemas.settings import Chosen
from cortex.services.llm_engine.client import NO_PROJECT, READY
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC

BEDROCK, DIRECT, VERTEX = (provider_of(name) for name in ("bedrock", "direct", "vertex"))
WITH_A_KEY = pytest.mark.parametrize("provider", [DIRECT, BEDROCK], ids=lambda provider: provider.id)
UNLOCK = "Open Keychain Access, unlock “login” there, and try again."


@pytest.mark.parametrize("provider", PROVIDERS.values(), ids=lambda provider: provider.id)
def test_every_provider_that_cortex_knows_is_known_here(provider: Provider) -> None:
    assert provider_of(provider.id) is provider
    assert len(about_the_key(provider, None)) > 20, "there is something to say about its key"


def test_until_somebody_has_chosen_the_page_shows_what_cortex_would_use() -> None:
    """A name that nobody knows here may come from a newer Cortex."""

    assert provider_of(Chosen().claude_through) is FIRST is provider_of("a newer one") is DIRECT


def test_whoever_switches_it_on_agrees_to_the_terms_that_cortex_asks_for() -> None:
    config = LLMConfig(privacy=LLMPrivacyConfig(
        planner_mode="external_redacted", external_context_enabled=True, consent_revision=TERMS
    ))
    assert config.privacy.external_transport_enabled


# -- a key ------------------------------------------------------------------


@pytest.mark.parametrize(("pasted", "provider"), [
    (FROM_ANTHROPIC, DIRECT), (FOR_BEDROCK, BEDROCK), ("bedrock-api-key-" + "x1Y=" * 60, BEDROCK),
])
def test_a_key_that_was_only_pasted_finds_its_provider(pasted: str, provider: Provider) -> None:
    assert whose(pasted) is provider and not_a_key(provider, pasted) == ""
    other = BEDROCK if provider is DIRECT else DIRECT
    assert other.name in not_a_key(other, pasted), "elsewhere it is said where it goes, or whence it is"


@pytest.mark.parametrize(("pasted", "why"), [
    ("sk-ant-admin01-" + "x" * 90, "This key manages an account. Make one for the API."),
    ("sk-ant-oat01-" + "x" * 90, "This is a sign-in and no key. Make a key for the API."),
    ("sk-proj-" + "x" * 90, "A key begins with sk-ant-api."),
    ("AKIA" + "X" * 16, "This is only the name of an access key."),
    ("AIza" + "x" * 35, "This key is not from Amazon Bedrock."),
    ("two words", "A key has no spaces in it."),
    ("sk-ant-api03-" + "x" * 40 + "\n" + "x" * 40, "A key has no spaces in it."),
    ("ABSK", "That is too short for a key."),
])
def test_what_cannot_be_a_key_is_told_apart_also_where_nobody_said_from_whom(pasted: str, why: str) -> None:
    said = not_a_key(whose(pasted), pasted)
    assert said.startswith(why) and pasted not in said, "what was pasted is not repeated"


@WITH_A_KEY
@pytest.mark.parametrize(("there", "state", "said"), [
    (None, "", ""),
    (None, READY, ""),
    (False, "", ""),
    (False, NO_KEY, ""),
    (False, READY, "Cortex has found one where it was started. If you paste one here, it takes that."),
    (True, "", "There is one in the Keychain."),
    (True, READY, "There is one in the Keychain."),
    (True, NO_KEY, UNLOCK),
    (True, KEYCHAIN_SILENT, UNLOCK),
    (False, KEYCHAIN_SILENT, UNLOCK),
])
def test_what_is_known_about_a_key_and_no_more(
    provider: Provider, there: bool | None, state: str, said: str
) -> None:
    """Where none is known of, it says whence one comes. Cortex may answer before anybody has
    looked into the Keychain, and then it is not known either."""

    whence = "From the Claude Console" if provider is DIRECT else "From your Amazon account"
    assert about_the_key(provider, there, state).startswith(said or whence)


@pytest.mark.parametrize(("state", "does"), [
    ("", ""), (READY, ""), (NO_KEY, "gcloud auth application-default login"),
    (NO_PROJECT, "gcloud auth application-default set-quota-project"),
])
def test_whoever_goes_through_google_hears_what_is_missing_there(state: str, does: str) -> None:
    """There may be a sign-in, and nobody has said which project pays. Cortex reads both in the
    file that these two commands write, and nowhere else."""

    whence, said = about_the_key(VERTEX, None), about_the_key(VERTEX, None, state)
    assert "Keychain" not in said and not VERTEX.takes_a_key
    assert said.startswith(whence) and does in said and (said == whence) is not bool(does)


def test_before_a_key_is_kept_it_is_said_which_one_works_and_who_is_asked_about_it() -> None:
    """The Console offers one for the whole organization as well, and that opens nothing here.
    Anthropic has a question that costs nothing. The others have none, so nobody is asked."""

    assert "for a single workspace" in about_the_key(DIRECT, False)
    for provider in PROVIDERS.values():
        asks = "Cortex asks Anthropic once whether it works." in about_the_key(provider, False)
        assert asks is provider.tells_whether_a_key_works is (provider is DIRECT)


@pytest.mark.parametrize(("provider", "came", "said"), [
    (DIRECT, "works", ""),
    (DIRECT, "", "There is one in the Keychain."),
    (DIRECT, "busy", "There is one in the Keychain."),
    (DIRECT, "account_limit", "There is one in the Keychain."),
    (DIRECT, "auth_error", "Paste another one here."),
    (DIRECT, "workspace_missing", "Make one for a single workspace, and paste it here."),
    (BEDROCK, "", "There is one in the Keychain. Whether it works shows with a request."),
    (
        BEDROCK, "auth_error",
        "It opens one region. Choose the one where you have made it, or paste another one here.",
    ),
])
def test_beside_the_key_stands_what_to_do_and_not_once_more_what_is_wrong(
    provider: Provider, came: str, said: str
) -> None:
    """That is said at the top of the page. If all is well there is nothing to add."""

    assert about_the_key(provider, True, READY, came) == said
    assert about_the_key(provider, True, KEYCHAIN_SILENT, came) == UNLOCK, "nobody can ask about it then"


# -- money, and where Amazon is asked ----------------------------------------


@pytest.mark.parametrize(("amount", "written"), [
    (None, "None"), (5.0, "$5"), (1.5, "$1.50"), (0.5, "$0.50"), (20, "$20"),
])
def test_an_amount_is_written_as_on_a_price_tag(amount: float | None, written: str) -> None:
    assert dollars(amount) == written


def test_a_region_is_called_by_its_place_and_by_its_name() -> None:
    assert region("us-east-2") == "Ohio, us-east-2" and region("ca-central-1") == "ca-central-1"
    assert ("Ohio, us-east-2", US_EAST) in REGIONS
