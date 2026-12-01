"""Declarative scenario registry for all warmup behavior families."""

from __future__ import annotations

from dataclasses import dataclass

from ks_core.schema.warmup import ScenarioMode, WarmupActionClass
from ks_core.warmup.capabilities import is_action_allowed


@dataclass(frozen=True)
class ScenarioDefinition:
    scenario_id: str
    goal: str
    action_class: WarmupActionClass
    modes: frozenset[ScenarioMode]
    requires_writer: bool = False
    requires_knowledge: bool = False
    requires_incoming: bool = False
    requires_topic: bool = False


def _scenario(
    scenario_id: str,
    goal: str,
    action_class: WarmupActionClass,
    *modes: ScenarioMode,
    requires_writer: bool = False,
    requires_knowledge: bool = False,
    requires_incoming: bool = False,
    requires_topic: bool = False,
) -> ScenarioDefinition:
    return ScenarioDefinition(
        scenario_id=scenario_id,
        goal=goal,
        action_class=action_class,
        modes=frozenset(modes),
        requires_writer=requires_writer,
        requires_knowledge=requires_knowledge,
        requires_incoming=requires_incoming,
        requires_topic=requires_topic,
    )


SCENARIOS = (
    _scenario("P01", "inspect_account", WarmupActionClass.BG_READ, ScenarioMode.OBSERVE),
    _scenario(
        "P02",
        "read_updates",
        WarmupActionClass.BG_READ,
        ScenarioMode.OBSERVE,
        ScenarioMode.PASSIVE,
        ScenarioMode.COMMUNITY,
        ScenarioMode.MAINTENANCE,
        ScenarioMode.PASSIVE_SHARED,
    ),
    _scenario(
        "P03",
        "evaluate_target",
        WarmupActionClass.BG_READ,
        ScenarioMode.PASSIVE,
        ScenarioMode.COMMUNITY,
        ScenarioMode.PASSIVE_SHARED,
    ),
    _scenario("P04", "join_target", WarmupActionClass.BG_JOIN, ScenarioMode.PASSIVE),
    _scenario(
        "P05",
        "mark_read",
        WarmupActionClass.BG_READ_MARK,
        ScenarioMode.PASSIVE,
        ScenarioMode.COMMUNITY,
        ScenarioMode.PASSIVE_SHARED,
    ),
    _scenario(
        "P06",
        "research_topic",
        WarmupActionClass.BG_READ,
        ScenarioMode.PASSIVE,
        ScenarioMode.COMMUNITY,
        ScenarioMode.PASSIVE_SHARED,
    ),
    _scenario("P07", "leave_target", WarmupActionClass.BG_LEAVE, ScenarioMode.PASSIVE),
    _scenario(
        "C01", "react_to_post", WarmupActionClass.BG_REACTION, ScenarioMode.COMMUNITY, ScenarioMode.PASSIVE_SHARED
    ),
    _scenario("C02", "vote_poll", WarmupActionClass.BG_VOTE, ScenarioMode.COMMUNITY),
    _scenario("C03", "clarify_question", WarmupActionClass.BG_FREE_CHAT, ScenarioMode.COMMUNITY, requires_writer=True),
    _scenario(
        "C04",
        "answer_question",
        WarmupActionClass.BG_FREE_CHAT,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_knowledge=True,
    ),
    _scenario(
        "C05", "contribute_discussion", WarmupActionClass.BG_FREE_CHAT, ScenarioMode.COMMUNITY, requires_writer=True
    ),
    _scenario(
        "C06",
        "reply_forum_topic",
        WarmupActionClass.BG_FREE_CHAT,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_topic=True,
    ),
    _scenario(
        "R01",
        "continue_after_answer",
        WarmupActionClass.BG_DIALOG_TURN,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_incoming=True,
    ),
    _scenario(
        "R02",
        "correct_own_answer",
        WarmupActionClass.BG_DIALOG_TURN,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_knowledge=True,
        requires_incoming=True,
    ),
    _scenario("R03", "close_thread", WarmupActionClass.BG_READ, ScenarioMode.COMMUNITY),
    _scenario(
        "R04",
        "answer_mention",
        WarmupActionClass.BG_DIALOG_TURN,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_incoming=True,
    ),
    _scenario(
        "R05",
        "merge_thread_replies",
        WarmupActionClass.BG_DIALOG_TURN,
        ScenarioMode.COMMUNITY,
        requires_writer=True,
        requires_incoming=True,
    ),
    _scenario(
        "M01",
        "rest",
        WarmupActionClass.BG_READ,
        ScenarioMode.OBSERVE,
        ScenarioMode.PASSIVE,
        ScenarioMode.COMMUNITY,
        ScenarioMode.MAINTENANCE,
        ScenarioMode.PASSIVE_SHARED,
    ),
    _scenario("M02", "return_after_pause", WarmupActionClass.BG_READ, ScenarioMode.MAINTENANCE),
    _scenario(
        "M03", "maintain_ready", WarmupActionClass.BG_READ, ScenarioMode.MAINTENANCE, ScenarioMode.PASSIVE_SHARED
    ),
    _scenario("M04", "review_target_quality", WarmupActionClass.BG_READ, ScenarioMode.MAINTENANCE),
    _scenario("M05", "evolve_interests", WarmupActionClass.BG_READ, ScenarioMode.MAINTENANCE),
    _scenario("S01", "shared_read", WarmupActionClass.BG_READ, ScenarioMode.PASSIVE_SHARED),
    _scenario("S02", "shared_react", WarmupActionClass.BG_REACTION, ScenarioMode.PASSIVE_SHARED),
    _scenario(
        "S03",
        "comment_on_post",
        WarmupActionClass.BG_POST_COMMENT,
        ScenarioMode.COMMUNITY,
        ScenarioMode.PASSIVE_SHARED,
        requires_writer=True,
    ),
    _scenario("S04", "bot_button", WarmupActionClass.BG_BOT_BUTTON, ScenarioMode.PASSIVE_SHARED),
    _scenario("S05", "yield_for_work", WarmupActionClass.BG_READ, ScenarioMode.PASSIVE_SHARED),
    _scenario(
        "S06", "resume_after_detach", WarmupActionClass.BG_READ, ScenarioMode.COMMUNITY, ScenarioMode.MAINTENANCE
    ),
)


class ScenarioRegistry:
    def __init__(self, definitions: tuple[ScenarioDefinition, ...] = SCENARIOS) -> None:
        self._by_goal = {definition.goal: definition for definition in definitions}
        if len(self._by_goal) != len(definitions):
            raise ValueError("scenario goal must be unique")

    def resolve(self, goal: str, mode: ScenarioMode) -> ScenarioDefinition | None:
        definition = self._by_goal.get(goal)
        if definition is None or mode not in definition.modes:
            return None
        if not is_action_allowed(mode, definition.action_class):
            return None
        return definition
