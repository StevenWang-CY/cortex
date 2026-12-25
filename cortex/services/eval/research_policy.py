"""Draws by chance whether to speak, in a way that anybody can draw again.

One epoch of a study is a micro-randomised trial with two arms, silence and a
suggestion, each as likely as the other. A draw is a keyed hash of the study, the
decision point and a counter, so whoever has the seed can check every one of them.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID, uuid5

from cortex.application.clock import Clock
from cortex.libs.schemas.policy import (
    PolicyArm,
    PolicyContextSnapshot,
    PolicyDecisionRecord,
    policy_payload_sha256,
)

RESEARCH_POLICY_NAME = "cortex-research-mrt"
RESEARCH_POLICY_VERSION = "3.0.0"
CHANCES: dict[PolicyArm, float] = {"no_action": 0.5, "suggest_only": 0.5}

_RANDOMIZATION_NAMESPACE = UUID("671d7fa7-b024-4bbb-931a-b33b77ce95be")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_CONSENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class ResearchPolicySettings:
    """What is laid down before an epoch begins and does not change until it ends."""

    study_id: str
    study_epoch: str
    consent_version: str
    seed_hex: str
    specification_sha256: str

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.study_id) or not _NAME.fullmatch(self.study_epoch):
            raise ValueError("a study and its epoch need names")
        if not _CONSENT.fullmatch(self.consent_version):
            raise ValueError("a study needs a consent of its own")
        if not _SHA256.fullmatch(self.seed_hex):
            raise ValueError("seed_hex must be 32 bytes in lowercase hexadecimal")
        if not _SHA256.fullmatch(self.specification_sha256):
            raise ValueError("specification_sha256 must be a lowercase SHA-256")


class ResearchRandomizedPolicy:
    """Draws, and counts its draws. The count is kept with every decision, so that none
    is made twice after a restart."""

    policy_name = RESEARCH_POLICY_NAME
    policy_version = RESEARCH_POLICY_VERSION

    def __init__(
        self,
        settings: ResearchPolicySettings,
        *,
        clock: Clock,
        state: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings
        self._clock = clock
        self._counter = 0 if state is None else self._counted(state)

    @property
    def counter(self) -> int:
        return self._counter

    def belongs(self, state: dict[str, Any]) -> bool:
        """Whether this state is one of the same epoch, laid down in the same way."""

        fixed = {**self._fixed()}
        return {name: state.get(name) for name in fixed} == fixed

    def state(self) -> dict[str, Any]:
        state = {**self._fixed(), "counter": self._counter}
        return {**state, "state_sha256": policy_payload_sha256(state)}

    def _fixed(self) -> dict[str, Any]:
        return {
            "schema_version": "research-policy-state/3.0",
            "policy_name": self.policy_name,
            "policy_version": self.policy_version,
            **asdict(self.settings),
        }

    def _counted(self, state: dict[str, Any]) -> int:
        kept = {name: value for name, value in state.items() if name != "state_sha256"}
        if state.get("state_sha256") != policy_payload_sha256(kept):
            raise ValueError("the state of the study does not match its checksum")
        if not self.belongs(state):
            raise ValueError("the state belongs to another epoch")
        counter = state.get("counter")
        if not isinstance(counter, int) or counter < 0:
            raise ValueError("the state does not say how often was drawn")
        return counter

    def draw(
        self, point: UUID, *, session: str, context: PolicyContextSnapshot
    ) -> tuple[PolicyDecisionRecord, dict[str, Any]]:
        """Decide for one decision point. Returns the decision and the state after it."""

        settings, counter = self.settings, self._counter
        message = f"{settings.study_id}|{settings.study_epoch}|{point}|{counter}".encode()
        digest = hmac.new(bytes.fromhex(settings.seed_hex), message, hashlib.sha256).digest()
        chance = int.from_bytes(digest[:8], "big") / float(2**64)
        arm: PolicyArm = "no_action" if chance < CHANCES["no_action"] else "suggest_only"
        self._counter += 1
        state = self.state()
        return (
            PolicyDecisionRecord(
                decision_point_id=point,
                session_id=session,
                policy_name=self.policy_name,
                policy_version=self.policy_version,
                policy_state_sha256=str(state["state_sha256"]),
                context=context,
                propensities=dict(CHANCES),
                selected_arm=arm,
                selected_probability=CHANCES[arm],
                randomization_id=uuid5(_RANDOMIZATION_NAMESPACE, digest.hex()),
                random_seed_hex=settings.seed_hex,
                random_counter=counter,
                research_study_id=settings.study_id,
                research_study_epoch=settings.study_epoch,
                research_consent_version=settings.consent_version,
                research_specification_sha256=settings.specification_sha256,
                occurred_at_unix_ms=self._clock.unix_ms(),
                occurred_at_mono_ns=self._clock.monotonic_ns(),
                boot_id=self._clock.boot_id,
            ),
            state,
        )


__all__ = [
    "CHANCES",
    "RESEARCH_POLICY_NAME",
    "RESEARCH_POLICY_VERSION",
    "ResearchPolicySettings",
    "ResearchRandomizedPolicy",
]
