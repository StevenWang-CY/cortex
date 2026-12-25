"""The same Macs in a world without luck, where the test decides what happens."""

from __future__ import annotations

from typing import Any

from countermand.lab import Tape, Weather

from cortex.link.outcome import Trouble
from cortex.tests.simulation.macs import LinkStory


class Calm(LinkStory):
    """The same story without luck: the test decides what happens."""

    def __init__(self, macs: int = 2, *, alone: str = "quiet", short_logs: bool = False) -> None:
        self.news: list[tuple[str, Any]] = []
        super().__init__(Tape(replay=[]), Weather(), macs=macs)
        self.world.calm = True
        self.alone = dict.fromkeys(self.names, alone)
        self.short_logs = short_logs
        for name in self.names:
            self._hang_up(name)
            self._wake(name)
        self.relay = self._wake_relay(unwatched=False)
        self.dial(*self.names)

    def _hear(self, name: str, news: object) -> None:
        self.news.append((name, news))

    def node(self, name: str) -> Any:
        return self.macs[name].node

    def now(self, name: str) -> Any:
        return self._instant(name)

    def do(self, name: str, act: Any) -> None:
        self._at(name, act)
        self.deliver()

    def deliver(self) -> None:
        delivered = 0
        while arrivals := self.world.arrivals():
            self._arrive(arrivals[0])()
            delivered += 1
            assert delivered < 5_000, "they talk without end"
        self.check()

    def dial(self, *names: str) -> None:
        for name in names:
            self._dial(name)()
        self.deliver()

    def sit_down(self, name: str) -> None:
        self._sit_down(name)()
        self.deliver()

    def speak(self, name: str) -> str:
        """Try to interrupt. Returns why not, or nothing if it was allowed."""

        verdicts = []

        def act(node: Any, now: Any) -> Any:
            verdict, outcome = node.speak("suggestion", now)
            verdicts.append(verdict)
            return outcome

        self.do(name, act)
        if verdicts[0].may:
            self.deeds.spoke.append((self.world.now, name))
        return str(verdicts[0].why)

    def wait(self, milliseconds: int, *, awake: tuple[str, ...] | None = None) -> None:
        """Let time pass in small steps, with everybody's ticker running."""

        names = self.names if awake is None else awake
        while milliseconds > 0:
            step = min(milliseconds, 20_000)
            self.world.pass_time(step)
            milliseconds -= step
            for name in names:
                self._tick(name)()
            self.deliver()

    def troubles(self, name: str) -> list[str]:
        return [n.what for who, n in self.news if who == name and isinstance(n, Trouble)]
