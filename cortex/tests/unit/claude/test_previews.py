"""A request is shown first and sent once, exactly as it was read."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import (
    CONTEXT_SEND_CONFIRMATION,
    ContextPreviewRequest,
    ContextPreviewResponse,
    ContextSourceSelection,
)
from cortex.services.llm_engine import NoPlanner, context_broker, create_llm_client
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import (
    ExternalContextDisabledError,
    PreviewAuthorizationError,
    PrivacyAwarePlanner,
)
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.plan_draft import PlanDraft, draft_to_plan
from cortex.services.llm_engine.request import costs_at_most
from cortex.tests.support.claude import (
    AGREED,
    ANSWER,
    EVERYTHING,
    FACTS,
    WORK,
    NoKeychain,
    Reply,
    Sit,
)


class Transport:
    """Would send it."""

    model = "Claude Sonnet 5.6"

    def __init__(self) -> None:
        self.state = "ready"
        self.sent: list[tuple[Outbound, float]] = []
        self.finds = "ready"
        self.looked = 0
        self.closed = 0

    async def write_plan(self, outbound: Outbound, *, within: float) -> InterventionPlan:
        self.sent.append((outbound, within))
        return draft_to_plan(PlanDraft.model_validate(ANSWER), outbound)

    async def does_the_key_work(self) -> Any:
        return "works"

    def reload_credentials(self) -> bool:
        self.looked += 1
        self.state = self.finds
        return self.state == "ready"

    async def close(self) -> None:
        self.closed += 1


class World:
    """Somebody who has switched Claude on, and time that a test lets pass."""

    def __init__(self, privacy: LLMPrivacyConfig = AGREED) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.transport = Transport()
        self.planner = PrivacyAwarePlanner(
            LLMConfig(privacy=privacy), self.transport, clock=self.clock
        )

    async def shows(
        self, context: TaskContext = WORK, *, note: str = "", facts: Facts | None = FACTS,
        about: str = "", selection: ContextSourceSelection = EVERYTHING,
    ) -> ContextPreviewResponse:  # fmt: skip
        request = ContextPreviewRequest(
            task_context=context, selection=selection, extra_context=note
        )
        return await self.planner.preview_external_request(request, facts=facts, about=about)

    async def sends(
        self, shown: ContextPreviewResponse | str, phrase: str = ""
    ) -> InterventionPlan:
        name = shown if isinstance(shown, str) else shown.preview_id
        return await self.planner.confirm_external_request(
            name, phrase or CONTEXT_SEND_CONFIRMATION
        )

    async def cannot_send(self, shown: ContextPreviewResponse, phrase: str = "") -> str:
        with pytest.raises(PreviewAuthorizationError) as error:
            await self.sends(shown, phrase)
        assert not error.value.went
        return error.value.reason

    def wait(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1e9))


@pytest.fixture
def world() -> World:
    return World()


# -- shown first, and sent once ---------------------------------------------


async def test_what_was_read_goes_however_the_day_has_gone_on(world: World) -> None:
    context = WORK.model_copy(deep=True)
    shown = await world.shows(context, note="Is there a shorter way?")
    assert world.transport.sent == []
    assert shown.outbound_utf8_bytes == len(shown.outbound_user_prompt.encode())
    # Meanwhile they work on, and what was handed over is changed in place.
    assert context.editor_context is not None
    context.editor_context.visible_code = "a password somebody has just typed"
    context.goal = "something else"
    shown.outbound_context.goal = "something else"
    world.wait(599)
    answer = await world.sends(shown)
    assert answer.headline == ANSWER["headline"]
    [(sent, within)] = world.transport.sent
    assert (sent.words, within) == (shown.outbound_user_prompt, 30.0)
    assert await world.cannot_send(shown) == "context_preview_missing_or_replayed"
    assert len(world.transport.sent) == 1


async def test_after_ten_minutes_it_has_to_be_shown_anew(world: World) -> None:
    shown = await world.shows()
    assert shown.expires_at_unix_ms - world.clock.unix_ms() == 600_000
    world.wait(600)
    assert await world.cannot_send(shown) == "context_preview_expired"
    await world.shows()
    world.wait(600)
    await world.shows()
    assert world.planner.pending_preview_count == 1, "the old one does not count"
    assert world.transport.sent == []


async def test_words_that_can_no_longer_be_sent_are_not_kept() -> None:
    world = World(AGREED.model_copy(update={"preview_ttl_seconds": 0}))
    await world.shows()
    await asyncio.sleep(0.01)
    assert len(world.planner._pending) == 0


async def test_a_wrong_phrase_uses_it_up(world: World) -> None:
    shown = await world.shows()
    assert await world.cannot_send(shown, "yes") == "context_preview_confirmation_invalid"
    assert await world.cannot_send(shown) == "context_preview_missing_or_replayed"
    assert world.transport.sent == []


async def test_only_so_many_wait_and_the_oldest_goes_first(world: World) -> None:
    first, second, *_, last = [await world.shows() for _ in range(17)]
    assert world.planner.pending_preview_count == 16
    assert await world.cannot_send(first) == "context_preview_missing_or_replayed"
    for kept in (second, last):
        await world.sends(kept)


async def test_it_can_be_thrown_away(world: World) -> None:
    shown = await world.shows()
    assert await world.planner.cancel_preview(shown.preview_id)
    assert not await world.planner.cancel_preview(shown.preview_id)
    assert await world.cannot_send(shown) == "context_preview_missing_or_replayed"
    assert world.transport.sent == []


async def test_whoever_presses_for_the_person_gets_nothing_sent(world: World) -> None:
    """Switching Claude on is no permission to send whatever will be on the screen."""

    world.transport.state = world.transport.finds = "keychain_silent"
    with pytest.raises(PreviewAuthorizationError) as error:
        await world.planner.write_plan(FACTS, WORK, within=8.0)
    assert (error.value.reason, error.value.went) == ("context_preview_required", False)
    assert (world.transport.sent, world.transport.looked) == ([], 0), "macOS asks nobody for a card"


async def test_more_than_somebody_would_read_is_not_prepared(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    long = Facts("word " * 90, "word " * 90, tuple(["word " * 90] * 9))
    browser = WORK.browser_context
    assert browser is not None and WORK.editor_context is not None
    tabs = [
        browser.all_tabs[1].model_copy(update={"title": "word " * 90, "topic_hint": "x" * 99})
    ] * 90
    much = WORK.model_copy(
        update={
            "goal": "word " * 900,
            "editor_context": WORK.editor_context.model_copy(
                update={"visible_code": "x = 1\n" * 9_000}
            ),
            "browser_context": browser.model_copy(update={"all_tabs": tabs}),
        }
    )
    shown = await world.shows(much, facts=long, note="word " * 900)
    assert len(shown.outbound_user_prompt) < 17_000, "every part of it has a longest length"
    monkeypatch.setattr(context_broker, "_LONGEST", 100)
    with pytest.raises(ValueError, match="exceeds the hard privacy bound"):
        await world.shows()
    assert world.planner.pending_preview_count == 1


# -- the same words as before -----------------------------------------------


async def test_whoever_asks_anew_is_told_whether_it_is_the_same(world: World) -> None:
    assert not (await world.shows(about="one")).same_words_as_before
    world.wait(700)
    assert (await world.shows(about="one")).same_words_as_before
    assert not (await world.shows(about="one", note="Why?")).same_words_as_before
    assert not (await world.shows(about="one")).same_words_as_before, "the last one had a note"
    assert (await world.shows(about="one")).same_words_as_before


async def test_what_was_shown_about_something_else_does_not_count(world: World) -> None:
    await world.shows(about="one")
    await world.shows(about="two", note="Why?")
    assert (await world.shows(about="one")).same_words_as_before
    assert not (await world.shows(about="three")).same_words_as_before


async def test_only_the_last_of_so_many_things_are_remembered(world: World) -> None:
    for number in range(17):
        await world.shows(about=f"{number}")
    assert (await world.shows(about="1")).same_words_as_before
    assert not (await world.shows(about="0")).same_words_as_before


async def test_after_everything_is_forgotten_nothing_is_the_same_as_before(world: World) -> None:
    shown = await world.shows()
    world.planner.clear_previews()
    assert not (await world.shows()).same_words_as_before
    assert await world.cannot_send(shown) == "context_preview_missing_or_replayed"


# -- what stands beside the words -------------------------------------------


async def test_it_says_who_reads_it_where_and_for_how_much_at_most(world: World) -> None:
    shown = await world.shows()
    assert (shown.model, shown.retention.destination) == ("Claude Sonnet 5.6", "Anthropic")
    at_most = costs_at_most(world.planner.config, shown.outbound_user_prompt) / MICROS
    assert shown.costs_at_most_usd == at_most
    assert 0.04 < at_most < 0.06


# -- switched on, and with a key --------------------------------------------


async def test_terms_that_have_changed_are_agreed_to_by_nobody() -> None:
    world = World(AGREED.model_copy(update={"consent_revision": "older"}))
    assert world.planner.transport_state == "external_context_disabled"
    for ask in (
        world.shows(),
        world.planner.write_plan(FACTS, WORK),
        world.sends("ctx_" + "x" * 40),
    ):
        with pytest.raises(ExternalContextDisabledError, match="^external_context_disabled$"):
            await ask
    assert not world.planner.reload_credentials()
    assert await world.planner.does_the_key_work() == "unknown"
    assert (world.transport.looked, world.transport.sent) == (0, [])


@pytest.mark.parametrize("state", ["credentials_missing", "keychain_silent", "project_missing"])
async def test_without_a_key_it_is_looked_for_once_more_and_the_reason_is_said(
    world: World, state: str
) -> None:
    world.transport.state = world.transport.finds = state
    status = world.planner.privacy_status()
    assert (status.transport_state, status.network_allowed_by_configuration) == (state, False)
    with pytest.raises(ExternalContextDisabledError, match=f"^{state}$") as error:
        await world.shows()
    assert (error.value.went, world.transport.looked) == (False, 1)
    world.transport.finds = "ready"
    assert world.planner.transport_state == state, "to tell it asks nobody"
    assert await world.planner.look_again() == "ready"
    await world.sends(await world.shows())
    assert world.transport.looked == 2, "with a key nobody looks for another"


async def test_a_new_key_goes_to_whoever_sends(world: World) -> None:
    assert world.planner.reload_credentials()
    assert world.transport.looked == 1
    assert await world.planner.does_the_key_work() == "works"


async def test_whoever_is_not_asked_any_more_has_forgotten_everything(world: World) -> None:
    shown = await world.shows()
    await world.planner.close()
    assert (world.transport.closed, world.planner.pending_preview_count) == (1, 0)
    assert await world.cannot_send(shown) == "context_preview_missing_or_replayed"


# -- all of it together -----------------------------------------------------


async def test_from_the_settings_to_the_answer(sit: Sit, monkeypatch: pytest.MonkeyPatch) -> None:
    desk = await sit(Reply())
    client = create_llm_client(desk.config, clock=desk.clock, spending=desk.money)
    assert isinstance(client, PrivacyAwarePlanner) and client.transport_state == "ready"
    shown = await client.preview_external_request(
        ContextPreviewRequest(task_context=WORK, selection=EVERYTHING), facts=FACTS
    )
    assert desk.server.seen == []
    plan = await client.confirm_external_request(shown.preview_id, shown.confirmation_phrase)
    assert plan.headline == ANSWER["headline"]
    [arrived] = desk.server.seen
    assert arrived.body["messages"][0]["content"] == shown.outbound_user_prompt
    await client.close()


async def test_a_key_that_comes_later_is_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    keychain = NoKeychain(monkeypatch)
    client = create_llm_client(LLMConfig(privacy=AGREED))
    assert isinstance(client, PrivacyAwarePlanner)
    assert client.transport_state == "credentials_missing"
    keychain.keep("direct", "sk-ant-api03-" + "x" * 90)
    assert client.reload_credentials()
    assert client.transport_state == "ready"


async def test_whoever_has_not_switched_claude_on_gets_nobody_who_could_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def connects(*_: object, **__: object) -> None:
        raise AssertionError("nobody has asked for this")

    monkeypatch.setattr("cortex.services.llm_engine.AnthropicPlanner", connects)
    client = create_llm_client(LLMConfig())
    assert isinstance(client, NoPlanner)
    with pytest.raises(PlannerError, match="claude_is_off") as error:
        await client.write_plan(FACTS, WORK, within=8.0)
    assert not error.value.went
    older = AGREED.model_copy(update={"consent_revision": "older"})
    assert (
        create_llm_client(LLMConfig(privacy=older)).transport_state == "external_context_disabled"
    )
