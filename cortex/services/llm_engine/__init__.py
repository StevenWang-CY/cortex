"""Claude, for those who have switched it on.

==========================  ====================================================
:mod:`~.client`             What the rest of Cortex knows of it: a plan, or why not.
:mod:`~.context_broker`     Shows a request before it goes, and lets it go once. Or without
                            showing it, if somebody has said so.
:mod:`~.standing`           That they have said so, and to what.
:mod:`~.cleaning`           Makes what may go out of what is there.
:mod:`~.catalogue`          Every field there is, and under which choice it may go.
:mod:`~.redaction`          Takes secrets, folders and addresses out of a text.
:mod:`~.facts`              What Claude is told, and what stays here meanwhile.
:mod:`~.prompts`            What it is asked, and how Cortex speaks.
:mod:`~.request`            All of that as one request, and what it can cost.
:mod:`~.anthropic_planner`  Sends it, within a time and a sum of money.
:mod:`~.plan_draft`         What it may answer, and what Cortex makes of that.
:mod:`~.addresses`          Which pages a suggestion may open.
==========================  ====================================================

Who Claude can be asked through, and what it costs there, is in ``cortex.libs.llm``. What it has
cost is kept with the other limit, in ``cortex.link.service``, because both hold on all Macs. What
went is kept for a week, in ``cortex.storage.went_store``.
"""

from cortex.application.clock import Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.ports.spending import Spending
from cortex.libs.ports.went import Book
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.llm_engine.client import LLMClient, NoPlanner, PlannerError
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.services.llm_engine.standing import Ahead

__all__ = ["LLMClient", "NoPlanner", "PlannerError", "create_llm_client"]


def create_llm_client(
    config: LLMConfig | None = None,
    *,
    clock: Clock | None = None,
    spending: Spending | None = None,
    book: Book | None = None,
    ahead: Ahead | None = None,
) -> LLMClient:
    """What the settings ask for. Whoever has not switched Claude on gets a planner that has no
    way out of this Mac. Into ``book`` goes what is sent, and ``ahead`` knows whether anything may
    be sent that nobody has read. Without the one nothing goes, and without the other nothing goes
    unread.

    Nothing is sent here, but it may take some seconds: the key is looked for, and with one the
    library that sends is loaded. So call it in a thread.
    """

    cfg = config or LLMConfig()
    if cfg.privacy.planner_mode != "external_redacted":
        return NoPlanner()
    agreed = cfg.privacy.external_transport_enabled
    inner = AnthropicPlanner(cfg, clock=clock, spending=spending, book=book) if agreed else None
    return PrivacyAwarePlanner(cfg, inner, clock=clock, ahead=ahead)
