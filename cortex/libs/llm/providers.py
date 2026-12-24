"""Through whom Claude can be asked.

This table is the only place that knows the providers: what they are called, what opens them,
which part of the SDK speaks to them, where they work on a request, under which names they have
the models, what their errors mean, and how long they keep what they get. Whoever adds one adds
a row.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from cortex.libs.config.settings import LLMConfig, LogicalModelId, ProviderId
from cortex.libs.llm.google import SignIns
from cortex.libs.llm.keys import Keys, Pass


@dataclass(frozen=True, slots=True)
class Place:
    """Where a provider works on a request, and how it is asked to do so there."""

    regions: str
    """How the names of its regions begin. Empty: all that are left."""
    address: str
    where: str = ""
    """For a person, behind the name of the provider."""
    prefix: str = ""
    """What stands before the name of a model there."""
    share: float = 1.0
    """Of the prices in :mod:`~cortex.libs.llm.models`. To stay in one part of the world costs a
    tenth more."""


@dataclass(frozen=True, slots=True)
class Provider:
    id: ProviderId
    name: str
    """For a person."""
    opens: Keys | SignIns
    """What lets somebody in, and where it is found."""
    speaker: str
    """The class of the SDK that speaks to it."""
    shows: Callable[[Pass, str], Mapping[str, str]]
    """What that class is given: whatever opens the provider, and the region."""
    region: Callable[[LLMConfig], str]
    """What the settings say about where to ask."""
    places: tuple[Place, ...]
    """The first that fits the region counts."""
    says: tuple[tuple[str, str], ...]
    """What may stand in an error whose status says something else, and the reason it stands for.
    There is no other sign of these. If somebody writes them differently one day, the reason
    that goes with the status is told instead."""
    keeps: str
    """How long it keeps what it gets, for somebody who is about to send something."""
    rules: str
    """The address where it says so itself."""
    read_on: str
    """When somebody last looked whether it still does."""
    tells_whether_a_key_works: bool = False
    """It has a question that costs nothing and takes nothing of the person's along."""

    @property
    def takes_a_key(self) -> bool:
        """Somebody can give Cortex a key for it. Otherwise it goes by a sign-in."""

        return isinstance(self.opens, Keys)


_IN_AMERICA: Final = "in the United States"
_ANYWHERE: Final = "wherever there is room"

ANTHROPIC_KEY: Final = Keys(
    "cortex.anthropic", "api_key", "ANTHROPIC_API_KEY", letters="A-Za-z0-9_-", begins="sk-ant-api",
    others=(
        ("sk-ant-admin", "This key manages an account. Make one for the API."),
        ("sk-ant-oat", "This is a sign-in and no key. Make a key for the API."),
        ("ABSK|bedrock-api-key-", "This key is from Amazon Bedrock. Here goes one from Anthropic."),
    ),
)  # fmt: skip
BEDROCK_KEY: Final = Keys(
    "cortex.bedrock", "bearer_token", "AWS_BEARER_TOKEN_BEDROCK", letters="A-Za-z0-9+/=_&%-",
    others=(
        (
            "(AKIA|ASIA)[A-Z0-9]+$",
            "This is only the name of an access key. Make an API key for Bedrock.",
        ),
        (
            "[A-Za-z0-9/+]{40}$",
            "This is the secret part of an access key. Make an API key for Bedrock.",
        ),
        ("(?i)sk-ant-", "This key is from Anthropic. Here goes one from Amazon Bedrock."),
        (
            "(?i)sk-|AIza|ya29|gh[a-z]_|github_|xox|eyJ|hf_",
            "This key is not from Amazon Bedrock.",
        ),
    ),
)  # fmt: skip
"""Those for some hours are made by a program that anybody can read: ``bedrock-api-key-`` and an
address in Base64. Those that last longer begin with ``ABSK``, but Amazon says so nowhere. So only
what cannot be one is refused."""

PROVIDERS: Final[Mapping[ProviderId, Provider]] = MappingProxyType(
    {
        "direct": Provider(
            "direct", "Anthropic", ANTHROPIC_KEY,
            speaker="AsyncAnthropic", shows=lambda shown, region: {"api_key": shown.secret},
            region=lambda config: "",
            places=(Place("", "https://api.anthropic.com"),),
            says=(
                ("enforced_spend_limit_reached", "account_limit"),
                ("contract_spend_limit_reached", "account_limit"),
                ("You have reached your specified ", "account_limit"),
                ("Your credit balance is too low", "account_limit"),
                ("This API key is not scoped to a workspace", "workspace_missing"),
                ("must have data retention enabled", "retention_too_short"),
            ),
            keeps="Anthropic deletes what it gets and what Claude answers within 30 days. It keeps"
            " for longer what breaks its rules, and what a law tells it to keep. What your"
            " organization has agreed with Anthropic goes before that, and Cortex can’t see it.",
            rules="https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data",
            read_on="2026-12-24",
            tells_whether_a_key_works=True,
        ),
        "bedrock": Provider(
            "bedrock", "Amazon Bedrock", BEDROCK_KEY,
            speaker="AsyncAnthropicBedrock",
            # With a region and a key it never looks for boto3.
            shows=lambda shown, region: {"api_key": shown.secret, "aws_region": region},
            region=lambda config: config.bedrock.aws_region,
            places=(
                Place(
                    "us-", "https://bedrock-runtime.{region}.amazonaws.com", _IN_AMERICA,
                    prefix="us.anthropic.", share=1.1,
                ),
                Place(
                    "", "https://bedrock-runtime.{region}.amazonaws.com", _ANYWHERE,
                    prefix="global.anthropic.",
                ),
            ),
            # The others answer this with a reason for having stopped, and Amazon with a 400.
            says=(("could not be completed to match the schema", "invalid_response"),),
            keeps="Amazon passes nothing on to Anthropic. It names the models of which it keeps"
            " what it gets, and Claude Sonnet and Haiku are not among them. What goes to Claude"
            " Opus 5.6 it keeps for up to 30 days, and somebody there may read it. What your"
            " account at Amazon says goes before that, and Cortex can’t see it.",
            rules="https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html",
            read_on="2026-12-24",
        ),
        "vertex": Provider(
            "vertex", "Google Vertex AI", SignIns(),
            speaker="AsyncAnthropicVertex",
            shows=lambda shown, region: {
                "access_token": shown.secret, "project_id": shown.project, "region": region,
            },
            region=lambda config: config.google_region,
            places=(
                Place(
                    "us", "https://aiplatform.us.rep.googleapis.com/v1", _IN_AMERICA, share=1.1
                ),
                Place(
                    "eu", "https://aiplatform.eu.rep.googleapis.com/v1", "in the European Union",
                    share=1.1,
                ),
                Place("", "https://aiplatform.googleapis.com/v1", _ANYWHERE),
            ),
            says=(("requires data sharing", "retention_too_short"),),
            keeps="Google says that it keeps no record of what goes to Claude Sonnet and Haiku."
            " What goes to Claude Opus 5.6 it keeps for up to 30 days, and Anthropic can read it."
            " What your organization has agreed with Google goes before that, and Cortex can’t"
            " see it.",
            rules="https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention",
            read_on="2026-12-24",
        ),
    }
)  # fmt: skip
"""In the order in which they are offered."""


@dataclass(frozen=True, slots=True)
class Route:
    """The way to one model, as the settings say."""

    provider: Provider
    place: Place
    region: str
    model: LogicalModelId

    @property
    def address(self) -> str:
        return self.place.address.format(region=self.region)

    @property
    def model_there(self) -> str:
        """What the provider calls the model."""

        return f"{self.place.prefix}{self.model}"

    @property
    def receiver(self) -> str:
        """Who gets a request, and where it is worked on, for whoever is about to send one."""

        return ", ".join(part for part in (self.provider.name, self.place.where) if part)


def route(config: LLMConfig) -> Route:
    provider = PROVIDERS[config.provider]
    region = provider.region(config)
    place = next(place for place in provider.places if region.startswith(place.regions))
    return Route(provider, place, region, config.model_default)


__all__ = [
    "ANTHROPIC_KEY", "BEDROCK_KEY", "PROVIDERS", "Place", "Provider", "Route", "route",
]  # fmt: skip
