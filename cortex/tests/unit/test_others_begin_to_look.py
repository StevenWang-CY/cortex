"""Others begin to see the screen. What is private goes from it, wherever it stands open."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.services.keeping.today import IN_SIGHT
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.services.presentation.words import LOOKED_ON
from cortex.tests.support.claude import AGREED
from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Editor, Window

MINUTE = 60.0


async def _types(mac: PlayedMac) -> None:
    while True:
        mac.is_typed_on()
        await asyncio.sleep(7)


@pytest.mark.parametrize("page", ["today", "days"])
@pytest.mark.parametrize("somebody_types", [True, False])
def test_the_words_are_gone_within_five_seconds_while_somebody_sees_the_page(
    tmp_path: Path, page: str, somebody_types: bool
) -> None:
    """In a meeting nobody touches the Mac, and that is when others look."""

    async def story(time: PlayedTime) -> None:
        dice, mac, window = random.Random(3), PlayedMac(time.clock), Window()
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            await window.comes(Wire(daemon))
            window.say("GOAL_SET", title="a private goal")
            window.say("PAGE_WATCH", page=page, on=True)
            typing = asyncio.create_task(_types(mac)) if somebody_types else None
            await time.passes(3 * MINUTE)
            for _ in range(20):
                assert window.day.title == "a private goal"
                mac.mirrored = True
                await time.passes(IN_SIGHT + 0.1)
                assert window.day.hide_words and "private" not in window.day.model_dump_json()
                mac.mirrored = False
                await time.passes(IN_SIGHT + 20 * dice.random())
            if typing is not None:
                typing.cancel()
            await window.goes()

    in_played_time(story, within=40)


class Nobody:
    """Stands where Claude would be. Nothing goes in here."""

    model, state = "Claude Sonnet 5.6", "ready"

    def reload_credentials(self) -> bool:
        return True

    def break_off(self) -> None:
        """Nothing is on its way."""

    async def close(self) -> None:
        """And nothing will be."""


def test_a_request_to_claude_is_looked_after_like_the_day_for_as_long_as_it_stands_there(
    tmp_path: Path,
) -> None:
    """Whoever reads it has their own words and files in front of them, and does not touch the Mac."""

    async def story(time: PlayedTime) -> None:
        mac, window = PlayedMac(time.clock), Window()
        mac.was_left(20 * MINUTE)

        def words() -> str:
            return str(window.told("REQUEST_VIEW")[-1]["words"])

        planner = PrivacyAwarePlanner(LLMConfig(privacy=AGREED), Nobody(), clock=time.clock)  # type: ignore[arg-type]
        async with running(
            tmp_path, clock=time.clock, mac=mac, planner=lambda *_, **__: planner
        ) as daemon:
            await window.comes(Wire(daemon))
            terms = daemon.config.llm.privacy.required_consent_revision
            window.say("SETTINGS_SYNC", change={"claude": True, "claude_terms": terms})
            await time.passes(2 * MINUTE)
            before = len(await time.passes(10 * MINUTE))
            note = ContextSourceSelection(extra_context=True)
            view = await daemon.parts.asking.show(note, note="a private note")
            await time.passes(1)
            for _ in range(5):
                assert "a private note" in words()
                mac.mirrored = True
                await time.passes(IN_SIGHT + 0.1)
                assert words() == ""
                mac.mirrored = False
                await time.passes(IN_SIGHT + 7)
            await daemon.parts.asking.close(view.id)
            await time.passes(1)
            assert len(await time.passes(10 * MINUTE)) <= before + 1, "nobody wakes up for it now"
            await window.goes()

    in_played_time(story)


def test_another_program_comes_to_the_front_and_that_is_looked_at_at_once(tmp_path: Path) -> None:
    """Also while Cortex is paused: this is about the Mac, and not about the person."""

    async def story(time: PlayedTime) -> None:
        def page() -> str:
            return str(window.told("FOCUS_VIEW")[-1]["title"])

        mac, window, editor = PlayedMac(time.clock), Window(), Editor(time.clock, "/a.py")
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            wire = Wire(daemon)
            await window.comes(wire)
            await editor.comes(wire)
            window.say("GOAL_SET", title="a private goal")
            window.say("PAGE_WATCH", page="focus", on=True)
            await time.passes(MINUTE)
            for paused in (False, True):
                if paused:
                    window.say("PAUSE_ACT", kind="quiet")
                    await time.passes(1)
                mac.mirrored = True
                editor.say("IN_FRONT")
                await time.passes(0.1)
                assert window.day.hide_words and page() == LOOKED_ON[0]
                mac.mirrored = False
                editor.say("IN_FRONT")
                await time.passes(0.1)
                assert not window.day.hide_words and page() != LOOKED_ON[0]
            for surface in (window, editor):
                await surface.goes()

    in_played_time(story)


def test_nobody_wakes_up_for_a_page_that_nobody_sees(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        mac, window = PlayedMac(time.clock), Window()
        mac.was_left(20 * MINUTE)
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            await window.comes(Wire(daemon))
            await time.passes(2 * MINUTE)
            before = len(await time.passes(10 * MINUTE))
            window.say("PAGE_WATCH", page="today", on=True)
            await time.passes(1)
            assert len(await time.passes(10 * MINUTE)) >= 10 * MINUTE / IN_SIGHT - 1
            window.say("PAGE_WATCH", page="today", on=False)
            await time.passes(1)
            assert len(await time.passes(10 * MINUTE)) <= before + 1
            window.say("PAGE_WATCH", page="days", on=True)
            await time.passes(1)
            await window.goes()
            await time.passes(1)
            assert len(await time.passes(10 * MINUTE)) <= before + 1, "it is gone without a word"

    in_played_time(story)
