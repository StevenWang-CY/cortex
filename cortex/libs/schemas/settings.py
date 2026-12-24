"""What a person can choose, and how a window says so.

The daemon keeps the settings. The desktop shows them and asks for changes. A browser and
an editor hear only the few lines that concern them, and can change none.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cortex.libs.config.settings import REGION, US_EAST
from cortex.libs.schemas.privacy import ContextSourceSelection, Standing
from cortex.libs.schemas.ws_message import SettingsSync

Weekday = Literal[
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]
Hour = Annotated[int, Field(ge=0, le=24)]
Breaks = Literal["now and then", "every", "never"]
MOST_AN_HOUR = 6
"""Whoever is spoken to more often than that is not helped, whatever was set once."""


class Chosen(BaseModel):
    """Everything there is to choose, with what holds now."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    suggestions: bool = Field(True, description="Cortex may suggest something")
    execution_mode: Literal["suggest_only", "authorized"] = Field(
        "authorized", description="Whether a press carries a suggestion out, or it is only shown"
    )
    suggestions_an_hour: int | None = Field(
        2, ge=1, le=60,
        description="None, and more than six, count as six. Between two of them are always ten"
        " minutes. A break counts for neither",
    )  # fmt: skip
    reasons_off: tuple[Annotated[str, Field(max_length=40)], ...] = Field(
        (), max_length=16,
        description="What Cortex is not to speak about: 'same error', 'hard problem', 'adrift',"
        " 'scattered'. A name that nobody knows switches nothing off",
    )  # fmt: skip
    quiet_hours: dict[Weekday, tuple[tuple[Hour, Hour], ...]] = Field(
        default_factory=dict,
        description="For each day from which whole hour to which, in order and apart from each"
        " other: {'monday': [[9, 11], [18, 24]]}. A night is two of them. A day that is not"
        " mentioned has none",
    )

    offer_breaks: Breaks = Field(
        "now and then",
        description="'now and then' is once a day, after long work and at a good moment. 'every' is"
        " after as many minutes of work as break_after_minutes says",
    )
    break_after_minutes: int = Field(50, ge=15, le=180, description="For 'every'")

    keyboard_and_mouse: bool = Field(
        True,
        description="Cortex may estimate how undivided somebody's time is, from what is in front"
        " and whether anything goes on at the keys and the pointer",
    )
    look_if_there: bool = Field(
        False,
        description="The camera may open at most twice an hour, for two or three seconds, to see"
        " whether somebody is there whose hands are still",
    )
    camera: str = Field(
        "", max_length=200,
        description="macOS's name for the camera to use, from FocusView. Empty: the one of this Mac",
    )

    claude: bool = Field(False, description="Claude may be asked")
    claude_terms: str = Field(
        "", max_length=64, description="Which version of the terms somebody has agreed to"
    )
    claude_through: Literal["bedrock", "vertex", "direct"] = "direct"
    bedrock_region: str = Field(
        US_EAST, pattern=REGION, max_length=32,
        description="For 'bedrock': where the key was made, by Amazon's name for it",
    )  # fmt: skip
    claude_kinds: ContextSourceSelection = Field(
        default_factory=ContextSourceSelection,
        description="What goes along with a request that is shown first, unless somebody changes it"
        " there. A note is written for one request, and is never among them",
    )
    claude_ahead: Standing | None = Field(
        None,
        description="Set if Claude may be asked without showing each request first. It is given to"
        " an example, with go_ahead. Nobody can set it here, only take it back with null",
    )
    dollars_a_day: float | None = Field(
        1.5, gt=0, le=1_000, description="In any 24 hours. None is no limit"
    )

    new_tab_page: bool | None = Field(
        None, description="Cortex draws new tabs in the browser. None until somebody chose"
    )

    verbose: bool = Field(False, description="Write more into the log, for support")

    @field_validator("claude_kinds")
    @classmethod
    def _without_a_note(cls, kinds: ContextSourceSelection) -> ContextSourceSelection:
        return kinds.model_copy(update={"extra_context": False})

    @field_validator("verbose", mode="before")
    @classmethod
    def _of_anything(cls, value: object) -> object:
        """A window may still name the parts that are to write more. All of them do, or none."""

        return bool(value) if isinstance(value, (list, tuple)) else value


class SettingsAct(BaseModel):
    """``SETTINGS_SYNC`` from the desktop: somebody has changed something."""

    model_config = ConfigDict(extra="forbid")

    change: dict[str, Any] = Field(
        default_factory=dict, description="By their names in Chosen, only those that changed"
    )
    older: dict[str, Any] | None = Field(
        None,
        description="What a window up to 0.6 has kept by itself. It is taken over once, while"
        " nothing_chosen says that there is nothing here yet",
    )
    new_key: bool = Field(False, description="A key for Claude was put into the keychain just now")
    go_ahead: str | None = Field(
        None, max_length=160, repr=False,
        description="Somebody has read the example of this name, and Claude may be asked for such"
        " things from now on without showing them first",
    )  # fmt: skip


class SettingsReport(SettingsSync):
    """``SETTINGS_SYNC`` to the desktop, with everything it shows."""

    settings: Chosen
    nothing_chosen: bool = Field(
        False, description="The window may send what it has kept itself so far, as older"
    )
    refused: dict[str, str] = Field(
        default_factory=dict,
        description="What was just asked for and does not hold, and why. It is said once, in the"
        " answer to it",
    )
    troubles: dict[str, str] = Field(
        default_factory=dict, description="What is switched on and does not work, and why"
    )
    notes: dict[str, str] = Field(
        default_factory=dict,
        description="What there is to say about a setting that holds: since when, and for what",
    )


__all__ = [
    "MOST_AN_HOUR",
    "Breaks",
    "Chosen",
    "SettingsAct",
    "SettingsReport",
    "Weekday",
]
