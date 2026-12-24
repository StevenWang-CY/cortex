"""What there is to say about Claude: through whom, with which key, and for how much."""

from __future__ import annotations

from typing import get_args

import pytest

from cortex.apps.desktop_shell.views.claude.model import (
    AHEAD,
    FIRST,
    LACKS,
    LOCKED,
    NO_KEY,
    NO_PROJECT,
    OFF,
    ON,
    PROVIDERS,
    READY,
    REGIONS,
    TERMS,
    Facts,
    Money,
    Provider,
    about_the_key,
    dollars,
    first_line,
    needs,
    not_a_key,
    provider_of,
    region,
    whose,
)
from cortex.libs.config.settings import US_EAST, LLMConfig, LLMPrivacyConfig
from cortex.libs.llm.wire import KeyAnswer
from cortex.libs.schemas.privacy import CONTEXT_DISCLOSURE_REVISION
from cortex.libs.schemas.settings import Chosen
from cortex.services.llm_engine import client
from cortex.services.llm_engine.client import FOR_A_CARD
from cortex.services.presentation.words import number
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC

BEDROCK, DIRECT, VERTEX = (provider_of(name) for name in ("bedrock", "direct", "vertex"))
ALL = pytest.mark.parametrize("provider", PROVIDERS.values(), ids=lambda provider: provider.id)
WITH_A_KEY = pytest.mark.parametrize("provider", [DIRECT, BEDROCK], ids=lambda provider: provider.id)


@ALL
def test_every_provider_that_cortex_knows_is_known_here(provider: Provider) -> None:
    assert provider_of(provider.id) is provider
    assert len(about_the_key(provider, None, "")) > 20, "there is something to say about its key"


def test_until_somebody_has_chosen_the_page_shows_what_cortex_would_use() -> None:
    """A name that nobody knows here may come from a newer Cortex."""

    assert provider_of(Chosen().claude_through) is FIRST is provider_of("a newer one") is DIRECT


def test_whoever_switches_it_on_agrees_to_the_terms_that_cortex_asks_for() -> None:
    config = LLMConfig(privacy=LLMPrivacyConfig(
        planner_mode="external_redacted", external_context_enabled=True, consent_revision=TERMS
    ))
    assert config.privacy.consent_revision == CONTEXT_DISCLOSURE_REVISION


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
    (True, "", "There is one in the Keychain. Whether it is good shows with the first request."),
    (True, READY, "There is one in the Keychain. Whether it is good shows with the first request."),
    (True, NO_KEY, "There is one in the Keychain, but Cortex can’t get at it."),
    (True, LOCKED, "There is one in the Keychain, but Cortex can’t get at it."),
    (False, LOCKED, "The Keychain does not say whether there is one. Open Keychain Access, unlock"),
])
def test_what_is_known_about_a_key_and_no_more(
    provider: Provider, there: bool | None, state: str, said: str
) -> None:
    """Where none is known of, it says whence one comes. Cortex may answer before anybody has
    looked into the Keychain, and then it is not known either."""

    whence = "From the Claude Console" if provider is DIRECT else "From your Amazon account"
    assert about_the_key(provider, there, state).startswith(said or whence)
    assert needs(provider) == "key"


@pytest.mark.parametrize(("state", "does"), [
    ("", ""), (READY, ""), (NO_KEY, "gcloud auth application-default login"),
    (NO_PROJECT, "gcloud auth application-default set-quota-project"),
])
def test_whoever_goes_through_google_hears_what_is_missing_there(state: str, does: str) -> None:
    """There may be a sign-in, and nobody has said which project pays. Cortex reads both in the
    file that these two commands write, and nowhere else."""

    whence = about_the_key(VERTEX, None, "")
    said = about_the_key(VERTEX, None, state)
    assert needs(VERTEX) == "sign-in" and "Keychain" not in said
    assert said.startswith(whence) and does in said and (said == whence) is not bool(does)


def test_before_a_key_is_made_it_is_said_which_one_works() -> None:
    """The Console offers one for the whole organization as well, and that opens nothing here."""

    assert "for a single workspace" in about_the_key(DIRECT, False, "")


def test_before_a_key_is_kept_it_is_said_who_will_be_asked_about_it() -> None:
    """Anthropic has a question that costs nothing. The others have none, so nobody is asked."""

    asks = "Cortex then asks Anthropic once whether it works. Nothing but the key goes along."
    for provider in PROVIDERS.values():
        said = about_the_key(provider, False, "")
        assert (asks in said) is provider.tells_whether_a_key_works is (provider is DIRECT)


@pytest.mark.parametrize(("answer", "said"), [
    ("works", "There is one in the Keychain, and it works."),
    ("refused", "There is one in the Keychain, and Anthropic does not take it. Paste another one here."),
    ("account_limit", (
        "There is one in the Keychain. The account behind it has no money left, or has reached a limit"
        " of its own."
    )),
    ("workspace_missing", (
        "There is one in the Keychain, and it is for a whole organization. Make one for a single workspace,"
        " and paste that here."
    )),
    ("no_answer", "There is one in the Keychain. Anthropic could not be asked whether it works."),
    ("unknown", "There is one in the Keychain. Whether it is good shows with the first request."),
    ("", "There is one in the Keychain. Whether it is good shows with the first request."),
])
def test_what_anthropic_says_to_a_key_is_said_here(answer: str, said: str) -> None:
    assert about_the_key(DIRECT, True, READY, answer) == said
    assert "can’t get at it" in about_the_key(DIRECT, True, LOCKED, answer), "nobody can ask about it then"
    assert answer in {*get_args(KeyAnswer), ""}


def test_a_key_that_amazon_does_not_take_may_be_for_another_region() -> None:
    assert about_the_key(PROVIDERS["bedrock"], True, READY, "refused") == (
        "There is one in the Keychain, and Amazon does not take it in this region. Choose the one where"
        " you have made it, or paste another one here."
    )


def test_there_are_words_for_everything_that_is_said_to_a_key() -> None:
    said = {about_the_key(DIRECT, True, READY, answer) for answer in get_args(KeyAnswer)}
    assert len(said) == len(get_args(KeyAnswer))


def test_these_are_the_words_in_which_cortex_says_how_it_stands() -> None:
    """Each of them is one of those that a planner can answer with."""

    known = {getattr(client, name) for name in dir(client) if name.startswith("TRANSPORT_")}
    assert {READY, *LACKS} == known - {client.TRANSPORT_DISABLED}


# -- money ------------------------------------------------------------------


@pytest.mark.parametrize(("amount", "written"), [
    (None, "None"), (5.0, "$5"), (1.5, "$1.50"), (0.5, "$0.50"), (20, "$20"),
])
def test_an_amount_is_written_as_on_a_price_tag(amount: float | None, written: str) -> None:
    assert dollars(amount) == written


@pytest.mark.parametrize(("money", "said", "used_up"), [
    (Money(None, 1.5), "In any 24 hours.", False),
    (Money(0.0, 1.5), "In any 24 hours. Nothing was spent.", False),
    (Money(0.003, 1.5), "In any 24 hours. Less than a cent was spent.", False),
    (Money(0.42, 1.5), "In any 24 hours. $0.42 was spent.", False),
    (Money(0.42, 1.5, fits=True), "In any 24 hours. $0.42 was spent.", False),
    (Money(1.44, 1.5, fits=False), (
        "In any 24 hours. $1.44 was spent, and one more request might cost more than is left."
    ), True),
    (Money(1.5, 1.5), (
        "In any 24 hours. It is reached, so Cortex writes by itself until some of it is a day old."
    ), True),
    (Money(2.0, None), "$2 was spent in the last 24 hours.", False),
    (Money(2.0, None, fits=False), "$2 was spent in the last 24 hours.", False),
    (Money(), "", False),
])
def test_the_limit_says_how_much_of_it_is_gone(money: Money, said: str, used_up: bool) -> None:
    """An unknown sum is not said to be nothing, and near the limit it is not said that one more
    request would go."""

    assert (money.line, money.is_used_up) == (said, used_up)


# -- the first line ---------------------------------------------------------


@pytest.mark.parametrize(("facts", "line", "meaning"), [
    (Facts(), "Cortex writes by itself.", OFF),
    (Facts(state=READY, there=True), "Cortex writes by itself.", OFF),
    (Facts(on=True), "Claude is switched on.", ON),
    (Facts(on=True, there=True), "Claude is switched on.", ON),
    (Facts(on=True, state=NO_KEY), "Claude needs a key.", "Until there is one, Cortex writes by itself."),
    (Facts(on=True, there=True, state=NO_KEY), "Cortex can’t get at the key.", "Until it can, it writes by itself."),
    (Facts(on=True, there=False, state=LOCKED), "Cortex can’t get at the key.", "Until it can, it writes by itself."),
    (Facts(True, VERTEX, state=NO_KEY), "Claude needs a sign-in.", "Until there is one, Cortex writes by itself."),
    (Facts(True, VERTEX, state=NO_PROJECT), "Claude needs a project at Google.", (
        "Until there is one, Cortex writes by itself."
    )),
    (Facts(on=True, state=READY), "Claude writes when you ask it.", ON),
    (Facts(on=True, state=READY, money=Money(1.6, 1.5)), "Claude is at its limit.", (
        "Until there is room again, Cortex writes by itself."
    )),
    (Facts(on=True, state=READY, money=Money(1.44, 1.5, fits=False)), "Claude is at its limit.", (
        "Until there is room again, Cortex writes by itself."
    )),
    (Facts(on=True, state=READY, money=Money(1.4, 1.5)), "Claude writes when you ask it.", ON),
    (Facts(on=True, there=True, state=READY, answer="refused"), "Anthropic does not take the key.", (
        "Until there is one that works, Cortex writes by itself."
    )),
    (Facts(on=True, there=True, state=READY, answer="account_limit", ahead=True), (
        "The account at Anthropic is at its limit."
    ), "Until there is room again, Cortex writes by itself."),
    (Facts(on=True, there=True, state=READY, answer="workspace_missing"), (
        "The key is for a whole organization."
    ), "Until there is one for a single workspace, Cortex writes by itself."),
    (Facts(on=True, there=True, state=READY, answer="works"), "Claude writes when you ask it.", ON),
    (Facts(on=True, there=True, state=READY, answer="no_answer"), "Claude writes when you ask it.", ON),
    (Facts(on=True, state=NO_KEY, money=Money(1.6, 1.5)), "Claude needs a key.", (
        "Until there is one, Cortex writes by itself."
    )),
    (Facts(on=True, there=True, state=READY, ahead=True), "Claude writes each suggestion.", AHEAD),
    (Facts(on=True, there=True, ahead=True), "Claude is switched on.", AHEAD),
    (Facts(on=False, ahead=True), "Cortex writes by itself.", OFF),
    (Facts(on=True, there=True, state=READY, money=Money(1.6, 1.5), ahead=True), "Claude is at its limit.", (
        "Until there is room again, Cortex writes by itself."
    )),
])
def test_the_first_line_says_who_writes(facts: Facts, line: str, meaning: str) -> None:
    assert first_line(facts) == (line, meaning)


def test_who_notices_and_who_writes_are_never_mixed_up() -> None:
    """Claude is given what Cortex has noticed. It watches nothing by itself."""

    for text in (OFF, ON, AHEAD):
        assert text.startswith("Cortex notices")


def test_whether_somebody_reads_it_before_it_goes_is_said_in_each_case() -> None:
    assert "Nothing of yours goes to it that you have not read and sent yourself." in ON
    assert "You read each request before it goes, unless you say that such ones may go ahead." in OFF
    assert "you don’t see the request first" in AHEAD and f"within {number(round(FOR_A_CARD))} seconds" in AHEAD


def test_a_region_is_called_by_its_place_and_by_its_name() -> None:
    assert region("us-east-2") == "Ohio, us-east-2" and region("ca-central-1") == "ca-central-1"
    assert ("Ohio, us-east-2", US_EAST) in REGIONS
