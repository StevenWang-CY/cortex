"""What can be set from outside: the names, what they mean, and what holds otherwise.

A setting comes from the environment (``CORTEX_LLM__MODEL_DEFAULT``), else from an
``.env`` file, else from ``defaults.yaml``, else from here. What somebody chooses in a window
is kept by the daemon (:mod:`cortex.services.keeping.settings`) and goes before all of these.

Versions up to 0.6 took almost any value. Whatever one of them means is read like that, and one
that says nothing counts as not set, so that nobody finds after an update that Cortex does not start.
The log names it, and never says what stood there. Only where a guess could send something elsewhere,
or change a study, it stays a mistake: :class:`NotUnderstood`.

Keys and tokens are no settings. Whoever needs one reads it from the keychain when it is
needed, and nothing in here ever puts one into the environment, which every program that
Cortex starts would inherit.
"""

from __future__ import annotations

import logging
import sys
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, get_args

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT

if TYPE_CHECKING:
    from cortex.libs.schemas.policy import MRTStudySpecification

logger = logging.getLogger(__name__)

_DEFAULTS = Path(__file__).with_name("defaults.yaml")
_PREFIX: Final = "CORTEX_"
_WITHIN: Final = "__"


def _called(*path: object) -> str:
    """What a setting is called in a file and in the environment."""

    return _PREFIX + _WITHIN.join(str(part).upper() for part in path)


def _not_set(name: str, holds: object) -> object:
    """In place of a value that says nothing here."""

    logger.warning("%s says nothing that Cortex knows. It counts as not set", name)
    return holds


class NotUnderstood(ValueError):
    """Something is set to what it cannot be. ``helps`` says so to a person. Neither that nor the
    error itself says what stands there."""

    def __init__(self, error: ValidationError) -> None:
        wrong = {_called(*one["loc"]): one["msg"] for one in error.errors(include_input=False)}
        super().__init__("; ".join(f"{name}: {why}" for name, why in wrong.items()))
        names, files = list(wrong), " or ".join(_env_files()).replace(str(Path.home()), "~")
        self.helps = (
            f"It can’t read what {' and '.join(names)} {'is' if len(names) == 1 else 'are'} set to."
            f" Change that in {files}, or in the environment, and open it again."
        )


def _bundle() -> Path | None:
    """Where the files of the app are, if this runs in ``Cortex.app``."""

    inside = getattr(sys, "_MEIPASS", None)
    return Path(inside) if inside and getattr(sys, "frozen", False) else None


def _env_files() -> tuple[str, ...]:
    """The last one that names a setting wins. The app brings none of its own: what holds when
    nobody has written anything stands in ``defaults.yaml``, and nowhere else."""

    if _bundle() is not None:
        return (str(Path.home() / "Library" / "Application Support" / "Cortex" / ".env"),)
    return ".env", ".env.local"


def _data_folder() -> str:
    """Where Cortex keeps what it remembers."""

    if _bundle() is not None:
        return str(Path.home() / "Library" / "Application Support" / "Cortex" / "Data")
    return "./storage"


LogicalModelId = Literal["claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"]
"""The models Cortex knows, by the names Anthropic gives them. What each costs stands in
``cortex.libs.llm.models``, and what others call it in ``cortex.libs.llm.providers``."""

_NEWEST: dict[str, LogicalModelId] = {
    "sonnet": "claude-sonnet-5-6", "opus": "claude-opus-5-6", "haiku": "claude-haiku-5-5",
}  # fmt: skip

ProviderId = Literal["direct", "bedrock", "vertex"]
"""Through whom Claude can be asked, the usual way first. ``direct`` is Anthropic itself. What
each of them is stands in ``cortex.libs.llm.providers``."""

Terms = Literal["context-disclosure-v1"]
TERMS: Final[Terms] = "context-disclosure-v1"
"""What may be sent to Claude, as the name of a list. Whoever switches Claude on agrees to it. When
something is added to the list, it gets another name, and nobody has agreed to that one yet."""


REGION: Final = r"^[a-z]{2}(-[a-z]+)+-[0-9]$"
"""What Amazon's names for its regions look like."""
US_EAST: Final = "us-east-2"


class BedrockConfig(BaseModel):
    """Claude through Amazon Bedrock."""

    aws_region: str = Field(
        US_EAST,
        pattern=REGION,
        description="The region that is asked. If it is in the United States, a request is worked"
        " on there. From any other, Amazon works on it wherever there is room, all over the world",
    )

    @field_validator("aws_region", mode="before")
    @classmethod
    def _as_amazon_writes_it(cls, value: object) -> object:
        return str(value).strip().lower() or US_EAST


class LLMPrivacyConfig(BaseModel):
    """Whether Claude may be asked, and under which terms.

    ``no_llm`` is the default: suggestions are made on this Mac and nothing is sent
    anywhere. ``external_redacted`` counts only together with
    ``external_context_enabled``, and even then each request is shown first, word for
    word, unless the person has said "Go ahead" to an example in the window.

    Agreeing holds for ``consent_revision``, and counts as long as that is ``TERMS``.
    """

    planner_mode: Literal["no_llm", "external_redacted"] = Field(
        "no_llm",
        description="With `external_redacted` Claude can be asked about an error or a hard problem, if"
        " the next one is on as well",
    )
    external_context_enabled: bool = Field(
        False,
        description="Something may leave this Mac for that. In the window one switch sets both",
    )
    consent_revision: str = Field(
        "",
        max_length=64,
        description=f"Which list of what may go somebody has agreed to. Today that is `{TERMS}`",
    )
    preview_ttl_seconds: int = Field(
        600, ge=15, le=600, description="So many seconds a request that was shown can be sent"
    )
    provider_retention_mode: Literal[
        "unverified",
        "provider_default",
        "zero_data_retention_contract",
    ] = Field(
        "unverified",
        description="What you have agreed with whoever receives the requests. Cortex can check none"
        " of it, and says so where it repeats it",
    )

    @field_validator("planner_mode", mode="before")
    @classmethod
    def _without_claude_there_is_one_way(cls, value: object) -> object:
        """Settings may still hold ``no_content``, which was another one."""

        return "no_llm" if value == "no_content" else value

    @property
    def required_consent_revision(self) -> Terms:
        """No setting: nobody can choose what others have to agree to."""

        return TERMS

    @property
    def external_transport_enabled(self) -> bool:
        """Whether somebody has switched Claude on under the terms that hold now."""

        return (
            self.planner_mode == "external_redacted"
            and self.external_context_enabled
            and self.consent_revision == self.required_consent_revision
        )


def _limit(name: str, value: object, holds: object) -> object:
    """In settings from versions up to 0.6, 0 stands for "no limit". Less than nothing could stand for
    it as well, or for a mistake, and that one would cost somebody money or peace."""

    try:
        most = float(str(value))
    except ValueError:
        return value
    if most < 0:
        return _not_set(name, holds)
    return None if most == 0 else value


class LLMConfig(BaseModel):
    """How Claude is reached, and what it may cost.

    Names that are not here are ignored, so an older ``.env`` does no harm.
    """

    model_config = ConfigDict(protected_namespaces=(), extra="ignore")

    provider: ProviderId = Field(
        "direct",
        description="Through whom Claude is asked: Anthropic itself (`direct`), Amazon Bedrock or"
        " Google Vertex AI",
    )
    bedrock: BedrockConfig = Field(default_factory=BedrockConfig)
    google_region: Literal["global", "us", "eu"] = Field(
        "global",
        description="Where Google works on a request: wherever there is room, in the United States"
        " or in the European Union",
    )
    google_project: str = Field(
        "",
        pattern=r"^[a-z0-9:.-]*$",
        description="Which project pays at Google. Empty: the one that the sign-in on this Mac"
        " names",
    )
    privacy: LLMPrivacyConfig = Field(default_factory=LLMPrivacyConfig)
    use_keychain: bool = Field(
        True,
        description="Look for the key in the Keychain. Without it, only a key in the environment"
        " counts, which is meant for those who develop",
    )

    model_default: LogicalModelId = Field(
        "claude-sonnet-5-6",
        description="The model that writes suggestions. `claude-opus-5-6` can be asked only where"
        " whatever is sent may be kept for 30 days: Anthropic refuses it to an organization that"
        " has agreed otherwise, Amazon until the account allows `aws_review`, and Google until the"
        " project shares it with Anthropic",
    )

    @field_validator("provider", mode="before")
    @classmethod
    def _of_those_there_are(cls, value: object) -> object:
        """Settings may still name a provider there was once, or one that was written by hand.
        Whoever has meant somebody else has to hear who is asked now."""

        named = str(value).strip().lower()
        if named in get_args(ProviderId):
            return named
        logger.warning("The provider in the settings is none. Claude is asked through Anthropic")
        return "direct"

    @field_validator("model_default", mode="before")
    @classmethod
    def _the_newest_of_its_family(cls, value: object) -> object:
        """Settings may still name a model there was once, or one by the name that a provider has
        for it."""

        return next((new for family, new in _NEWEST.items() if family in str(value)), value)

    daily_cost_budget_usd: float | None = Field(
        1.5,
        gt=0,
        description="What Claude may cost in any 24 hours. At this limit the rules write for"
        " themselves. 0 is no limit",
    )

    @field_validator("daily_cost_budget_usd", mode="before")
    @classmethod
    def _nothing_is_no_limit(cls, value: object) -> object:
        name = _called("llm", "daily_cost_budget_usd")
        return _limit(name, value, cls.model_fields["daily_cost_budget_usd"].default)


class InterventionConfig(BaseModel):
    """What a press may do, and how often Cortex may speak."""

    execution_mode: Literal["suggest_only", "authorized"] = Field(
        "authorized",
        description=(
            "With `authorized` a press does exactly what stands on the button. With `suggest_only`"
            " it does nothing"
        ),
    )
    undo_minutes: int = Field(
        5, ge=1, le=60, description="So many minutes somebody can take back what they agreed to"
    )
    max_interventions_per_hour: int | None = Field(
        2, ge=1, description="So many suggestions at most in any hour. More than six count as six"
    )

    @field_validator("execution_mode", mode="before")
    @classmethod
    def _nothing_is_done_without_a_press(cls, value: object) -> object:
        """Settings may still hold ``research_autonomous``, which was another way."""

        return "authorized" if value == "research_autonomous" else value

    @field_validator("max_interventions_per_hour", mode="before")
    @classmethod
    def _nothing_is_no_limit(cls, value: object) -> object:
        name = _called("intervention", "max_interventions_per_hour")
        return _limit(name, value, cls.model_fields["max_interventions_per_hour"].default)

    offer_breaks: Literal["now and then", "every", "never"] = Field(
        "now and then",
        description="`now and then` is once a day, after long work and at a good moment. `every` is"
        " after as many minutes of work as the next one says",
    )
    break_after_minutes: int = Field(
        50, ge=15, le=180, description="After how many minutes of work, if it is `every`"
    )


class APIConfig(BaseModel):
    """Where the programs of this Mac reach the daemon."""

    host: str = Field(
        "127.0.0.1", description="Where both listen. Nobody outside this Mac is to reach them"
    )
    port: int = Field(HTTP_API_PORT, description="For HTTP")
    ws_port: int = Field(
        WEBSOCKET_PORT,
        description="For the WebSocket. The extension of the browser knows these two numbers and no"
        " others. That of the editor has a setting for another",
    )
    expose_api_docs: bool = Field(
        False,
        description="Serve `/docs`, `/redoc` and `/openapi.json`. They ask for no key, so any program"
        " of this Mac can then read what can be asked of Cortex",
    )


class PolicyOutcomeConfig(BaseModel):
    """When a study looks at what came of a decision."""

    reward_window_seconds: int = Field(
        300, ge=30, le=86_400, description="So many seconds after a decision is looked at what came of it"
    )


class ResearchPolicyConfig(BaseModel):
    """The randomised study, which needs a consent of its own.

    Off by default. The seed of 32 bytes lets anybody who has it draw every decision
    again. The arms are silence and a suggestion, each as likely as the other.
    """

    enabled: bool = Field(False, description="The study runs. It needs the next four as well")
    study_id: str = Field(
        "", pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$", description="What it is called"
    )
    study_epoch: str = Field(
        "",
        pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$",
        description="Which run of it this is. Whatever is set here holds for all of that run",
    )
    consent_version: str = Field(
        "",
        pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$",
        description="Which text those who take part have agreed to",
    )
    seed_hex: str = Field(
        "",
        description="64 small hexadecimal digits. Whoever has them can draw every decision again",
    )
    bootstrap_samples: int = Field(
        1_000, ge=200, le=100_000, description="How often the report draws to find an interval"
    )
    analysis_seed: int = Field(
        0, ge=0, le=2**63 - 1, description="With the same number the report comes out the same"
    )
    eligibility_rule: str = Field(
        "Eligible when a rule has noticed something that has a step and was not shown "
        "within the last four hours.",
        min_length=1,
        max_length=500,
        description="When there is something to decide. It is written beside every decision",
    )
    availability_rule: str = Field(
        "Available when suggestions are switched on, somebody is present, the reason is neither "
        "switched off nor silent, nothing else is offered, the moment is a good one, and nothing "
        "speaks against it: no pause, quiet hours, hands at work, call or slides, ten minutes "
        "since the last one, and the limit of the hour is not reached.",
        min_length=1,
        max_length=500,
        description="When it can be decided",
    )
    missing_outcome_rule: str = Field(
        "Retain the decision point, mark the proximal outcome censored, and exclude it "
        "from the complete-case primary analysis.",
        min_length=1,
        max_length=500,
        description="What becomes of a decision if nobody knows what came of it",
    )
    contamination_rule: str = Field(
        "Retain the decision point, record every overlapping delivery, and exclude a "
        "contaminated proximal window from the primary analysis.",
        min_length=1,
        max_length=500,
        description="What becomes of one if another falls into its time",
    )

    @model_validator(mode="after")
    def _research_requires_frozen_epoch(self) -> ResearchPolicyConfig:
        if not self.enabled:
            return self
        if not self.study_id or not self.study_epoch or not self.consent_version:
            raise ValueError(
                "research mode requires study_id, study_epoch, and separate consent_version"
            )
        if len(self.seed_hex) != 64:
            raise ValueError("research seed_hex must encode exactly 32 bytes")
        try:
            bytes.fromhex(self.seed_hex)
        except ValueError as exc:
            raise ValueError("research seed_hex must be hexadecimal") from exc
        if self.seed_hex != self.seed_hex.lower():
            raise ValueError("research seed_hex must be lowercase")
        return self

    def mrt_specification(
        self,
        *,
        policy_name: str,
        policy_version: str,
        reward_version: str,
        proximal_window_seconds: int,
    ) -> MRTStudySpecification:
        """Build the sole frozen study specification for this config epoch."""

        from cortex.libs.schemas.policy import MRTStudySpecification

        return MRTStudySpecification(
            study_id=self.study_id,
            study_epoch=self.study_epoch,
            consent_version=self.consent_version,
            policy_name=policy_name,
            policy_version=policy_version,
            action_catalog=("no_action", "suggest_only"),
            reward_version=reward_version,
            proximal_window_seconds=proximal_window_seconds,
            eligibility_rule=self.eligibility_rule,
            availability_rule=self.availability_rule,
            missing_outcome_rule=self.missing_outcome_rule,
            contamination_rule=self.contamination_rule,
            bootstrap_samples=self.bootstrap_samples,
            analysis_seed=self.analysis_seed,
        )


class EvalConfig(BaseModel):
    """Whether Cortex speaks whenever it has noticed something, or draws first."""

    policy: Literal["deterministic", "research_randomized"] = Field(
        "deterministic", description="`research_randomized` is the study"
    )
    outcome: PolicyOutcomeConfig = Field(default_factory=PolicyOutcomeConfig)
    research: ResearchPolicyConfig = Field(default_factory=ResearchPolicyConfig)

    @field_validator("policy", mode="before")
    @classmethod
    def _nothing_learns_any_more(cls, value: object) -> object:
        """Settings may still name a policy that learned while it ran."""

        return "deterministic" if value in {"amip", "greedy", "uniform"} else value

    @model_validator(mode="after")
    def _research_mode_is_explicitly_enabled(self) -> EvalConfig:
        if self.policy == "research_randomized" and not self.research.enabled:
            raise ValueError("research_randomized policy requires eval.research.enabled=true")
        return self


_DAYS: Final = 3_650
"""Ten years. Nothing is kept for longer."""


class StorageConfig(BaseModel):
    """Where Cortex writes things down, and for how long they stay."""

    path: str = Field(
        default_factory=_data_folder,
        description="The folder of all of it. The app has it in"
        " `~/Library/Application Support/Cortex/Data`",
    )
    sqlite_filename: str = Field(
        "cortex.sqlite3",
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*\.sqlite3$",
        description="What the database is called. It is always in that folder",
    )
    sqlite_busy_timeout_ms: int = Field(
        5_000,
        ge=1,
        le=60_000,
        description="So many milliseconds somebody waits who finds the database locked",
    )
    backup_retention_count: int = Field(
        3, ge=1, le=20, description="Copies of the database, one from before each change of its form"
    )
    session_retention_days: int = Field(
        180,
        ge=1,
        le=_DAYS,
        description="For how many days your days and sessions are kept, and any copy of them that"
        " Cortex has made before an update",
    )
    error_retention_days: int = Field(
        90, ge=1, le=_DAYS, description="The same for suggestions, and for what a study writes"
    )
    max_total_size_mb: int = Field(
        500, description="So much all sessions may take. If a new one does not fit, the oldest go"
    )

    @field_validator("session_retention_days", "error_retention_days", mode="before")
    @classmethod
    def _nothing_goes_by_mistake(cls, value: object, info: ValidationInfo) -> object:
        """More days than there are to choose means as many as there are. Less than one could mean "none
        of it" or "all of it", and whatever is erased does not come back."""

        name = str(info.field_name)
        try:
            days = int(str(value))
        except ValueError:
            return value
        return min(days, _DAYS) if days >= 1 else _not_set(_called("storage", name), cls.model_fields[name].default)


class LinkConfig(BaseModel):
    """Several Macs of one person."""

    enabled: bool = Field(
        True,
        description="Whether this Mac may be linked to others at all. If not, it opens no"
        " connection for it, and goes by its own limits",
    )


_ALSO: Final = {"WARN": "WARNING", "CRITICAL": "ERROR", "FATAL": "ERROR"}
"""Other names for a level, as Python knows them. Nothing here is more important than an error."""


class LoggingConfig(BaseModel):
    """What the daemon writes about itself, for whoever looks for a mistake."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        "INFO", description="Whatever is less important than this is not written"
    )
    format: Literal["text", "json"] = Field(
        "text", description="One line for each event, for people or for programs"
    )

    @field_validator("level", "format", mode="before")
    @classmethod
    def _in_whichever_letters(cls, value: object, info: ValidationInfo) -> object:
        name, word = str(info.field_name), str(value).strip()
        word = _ALSO.get(word.upper(), word.upper()) if name == "level" else word.lower()
        field = cls.model_fields[name]
        return word if word in get_args(field.annotation) else _not_set(_called("logging", name), field.default)


class CortexConfig(BaseSettings):
    """Everything that can be set. Names that are not here are ignored: an older ``.env``
    does no harm."""

    model_config = SettingsConfigDict(
        env_prefix=_PREFIX,
        env_nested_delimiter=_WITHIN,
        env_file=_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm: LLMConfig = Field(default_factory=LLMConfig)
    intervention: InterventionConfig = Field(default_factory=InterventionConfig)
    api: APIConfig = Field(default_factory=APIConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    link: LinkConfig = Field(default_factory=LinkConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    eval: EvalConfig = Field(default_factory=EvalConfig)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings, env_settings, dotenv_settings, _DefaultsFile(settings_cls),
            file_secret_settings,
        )  # fmt: skip


class _DefaultsFile(PydanticBaseSettingsSource):
    """``defaults.yaml``."""

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        return defaults()


def defaults() -> dict[str, Any]:
    """What the file next to this one says."""

    return dict(yaml.safe_load(_DEFAULTS.read_text(encoding="utf-8")))


@lru_cache
def get_config() -> CortexConfig:
    """The configuration of this process, read once."""

    try:
        config = CortexConfig()
    except ValidationError as error:
        # It repeats what stands there, and may end up in a log.
        raise NotUnderstood(error) from None
    if _bundle() is not None and not Path(config.storage.path).expanduser().is_absolute():
        # An app is started from anywhere, and a folder next to "anywhere" is found by nobody.
        config.storage.path = _data_folder()
    return config


def reset_config() -> None:
    """Have it read again."""

    get_config.cache_clear()
