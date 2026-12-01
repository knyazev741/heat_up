"""Canonical warmup capability matrix shared by all services."""

from __future__ import annotations

from ks_core.schema.warmup import ScenarioMode, WarmupActionClass

_OBSERVE = {WarmupActionClass.BG_READ}
_PASSIVE = _OBSERVE | {
    WarmupActionClass.BG_JOIN,
    WarmupActionClass.BG_LEAVE,
    WarmupActionClass.BG_READ_MARK,
}
_SHARED = _OBSERVE | {
    WarmupActionClass.BG_READ_MARK,
    WarmupActionClass.BG_REACTION,
    WarmupActionClass.BG_POST_COMMENT,
    WarmupActionClass.BG_BOT_BUTTON,
}
_COMMUNITY = (
    _PASSIVE
    | _SHARED
    | {
        WarmupActionClass.BG_FREE_CHAT,
        WarmupActionClass.BG_DIALOG_TURN,
        WarmupActionClass.BG_VOTE,
    }
)


def is_action_allowed(mode: ScenarioMode, action: WarmupActionClass) -> bool:
    if action == WarmupActionClass.BG_PRIVATE:
        return False
    if mode == ScenarioMode.OBSERVE:
        return action in _OBSERVE
    if mode == ScenarioMode.PASSIVE:
        return action in _PASSIVE
    if mode == ScenarioMode.PASSIVE_SHARED:
        return action in _SHARED
    if mode in (ScenarioMode.COMMUNITY, ScenarioMode.MAINTENANCE):
        return action in _COMMUNITY
    return False
