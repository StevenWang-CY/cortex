"""What a new installation begins with.

It makes suggestions, and carries one out when somebody presses its button. Now and then it offers
a break. Claude is off, and the camera stays closed, until somebody has asked for them.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from cortex.libs.config.settings import CortexConfig, defaults
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.settings import from_config


def test_nothing_is_sent_or_offered_that_nobody_wanted() -> None:
    chosen = from_config(CortexConfig())
    assert (chosen.claude, chosen.look_if_there, chosen.verbose) == (False, False, False)
    assert (chosen.offer_breaks, chosen.reasons_off) == ("now and then", ())
    assert chosen.execution_mode == "authorized", "a press is an answer, and nothing else is"
    assert chosen == Chosen(), "a window that has not heard yet shows the same"


def _of(model: type[BaseModel]) -> dict[str, Any]:
    """What holds if neither the file nor the environment says anything."""

    found = {}
    for name, field in model.model_fields.items():
        value = field.get_default(call_default_factory=True)
        found[name] = _of(type(value)) if isinstance(value, BaseModel) else value
    return found


def test_the_file_and_the_code_say_the_same_about_every_setting() -> None:
    code = _of(CortexConfig)
    # It depends on whether this runs in the app.
    del code["storage"]["path"]
    assert defaults() == code
