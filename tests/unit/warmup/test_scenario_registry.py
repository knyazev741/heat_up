from ks_core.schema.warmup import ScenarioMode, WarmupActionClass
from ks_core.warmup.scenarios import SCENARIOS, ScenarioRegistry


def test_registry_contains_all_behavior_families() -> None:
    ids = {scenario.scenario_id for scenario in SCENARIOS}

    assert ids == {
        "P01", "P02", "P03", "P04", "P05", "P06", "P07",
        "C01", "C02", "C03", "C04", "C05", "C06",
        "R01", "R02", "R03", "R04", "R05",
        "M01", "M02", "M03", "M04", "M05",
        "S01", "S02", "S03", "S04", "S05", "S06",
    }


def test_shared_allows_only_shared_scenarios_and_capabilities() -> None:
    registry = ScenarioRegistry()

    assert registry.resolve("shared_read", ScenarioMode.PASSIVE_SHARED) is not None
    assert registry.resolve("react_to_post", ScenarioMode.PASSIVE_SHARED) is not None
    assert registry.resolve("comment_on_post", ScenarioMode.PASSIVE_SHARED) is not None
    assert registry.resolve("bot_button", ScenarioMode.PASSIVE_SHARED) is not None
    assert registry.resolve("clarify_question", ScenarioMode.PASSIVE_SHARED) is None
    assert registry.resolve("continue_after_answer", ScenarioMode.PASSIVE_SHARED) is None
    assert registry.resolve("vote_poll", ScenarioMode.PASSIVE_SHARED) is None


def test_exclusive_disables_all_scenarios() -> None:
    registry = ScenarioRegistry()

    for scenario in SCENARIOS:
        assert registry.resolve(scenario.goal, ScenarioMode.EXCLUSIVE) is None


def test_knowledge_and_topic_requirements_are_explicit() -> None:
    registry = ScenarioRegistry()

    answer = registry.resolve("answer_question", ScenarioMode.COMMUNITY)
    forum = registry.resolve("reply_forum_topic", ScenarioMode.COMMUNITY)

    assert answer is not None
    assert answer.requires_knowledge
    assert forum is not None
    assert forum.requires_topic
    assert answer.action_class == WarmupActionClass.BG_FREE_CHAT
