"""Deterministic capability gate; never delegates permissions to an LLM."""

from __future__ import annotations

from ks_api.domain.warmup.errors import WarmupCapabilityError
from ks_core.schema.warmup import ScenarioMode, WarmupActionClass
from ks_core.warmup.capabilities import is_action_allowed


class WarmupCapabilityPolicy:
    def is_allowed(self, mode: ScenarioMode, action: WarmupActionClass) -> bool:
        return is_action_allowed(mode, action)

    def assert_allowed(self, mode: ScenarioMode, action: WarmupActionClass) -> None:
        if not self.is_allowed(mode, action):
            raise WarmupCapabilityError(
                "capability_not_allowed",
                mode=mode.value,
                action=action.value,
            )
