import pytest

from ks_api.domain.warmup.capabilities import WarmupCapabilityPolicy
from ks_api.domain.warmup.errors import WarmupCapabilityError
from ks_core.schema.warmup import ScenarioMode, WarmupActionClass


@pytest.mark.parametrize(
    "action",
    [
        WarmupActionClass.BG_READ,
        WarmupActionClass.BG_REACTION,
        WarmupActionClass.BG_POST_COMMENT,
        WarmupActionClass.BG_BOT_BUTTON,
    ],
)
def test_passive_shared_allows_only_documented_background_actions(action: WarmupActionClass) -> None:
    policy = WarmupCapabilityPolicy()

    policy.assert_allowed(ScenarioMode.PASSIVE_SHARED, action)


@pytest.mark.parametrize(
    "action",
    [
        WarmupActionClass.BG_FREE_CHAT,
        WarmupActionClass.BG_PRIVATE,
        WarmupActionClass.BG_DIALOG_TURN,
        WarmupActionClass.BG_JOIN,
        WarmupActionClass.BG_LEAVE,
    ],
)
def test_passive_shared_rejects_dialogs_membership_and_private_actions(action: WarmupActionClass) -> None:
    policy = WarmupCapabilityPolicy()

    with pytest.raises(WarmupCapabilityError) as exc:
        policy.assert_allowed(ScenarioMode.PASSIVE_SHARED, action)

    assert exc.value.reason_code == "capability_not_allowed"


def test_exclusive_disables_all_warmup_actions() -> None:
    policy = WarmupCapabilityPolicy()

    for action in WarmupActionClass:
        assert not policy.is_allowed(ScenarioMode.EXCLUSIVE, action)


def test_community_allows_public_dialogue_but_never_private_dialogue() -> None:
    policy = WarmupCapabilityPolicy()

    policy.assert_allowed(ScenarioMode.COMMUNITY, WarmupActionClass.BG_FREE_CHAT)
    policy.assert_allowed(ScenarioMode.COMMUNITY, WarmupActionClass.BG_DIALOG_TURN)

    with pytest.raises(WarmupCapabilityError):
        policy.assert_allowed(ScenarioMode.COMMUNITY, WarmupActionClass.BG_PRIVATE)
