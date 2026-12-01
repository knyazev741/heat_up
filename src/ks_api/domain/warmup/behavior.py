"""Independent, persistent behavior generation without a cohort clock."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from ks_core.schema.warmup import BehaviorInstance, BehaviorPlan


class BehaviorInstanceGenerator:
    _FAMILIES = (
        "QUIET_READER",
        "TOPIC_FOLLOWER",
        "REACTOR",
        "DISCUSSION_LEARNER",
        "COMMUNITY_PARTICIPANT",
        "HELPFUL_PEER",
        "BROWSER",
        "MINIMALIST",
        "RETURNING_USER",
    )
    _INTERESTS = (
        "technology",
        "science",
        "books",
        "music",
        "movies",
        "sports",
        "fitness",
        "cooking",
        "travel",
        "photography",
        "cars",
        "crafts",
        "gardening",
        "pets",
        "games",
        "design",
        "history",
        "nature",
        "finance_news",
        "local_life",
    )
    _PLANNER_STYLES = ("analytical", "curious", "cautious", "context_first", "brief")
    _WRITER_STYLES = ("plain", "warm", "concise", "conversational", "reserved")
    _GOALS = ("read_updates", "review_target", "react_to_post", "rest", "community_question")

    def __init__(self, *, seed_factory: Callable[[], int], id_factory: Callable[[], str]) -> None:
        self._seed_factory = seed_factory
        self._id_factory = id_factory

    def _generate_one(self) -> BehaviorInstance:
        seed = self._seed_factory()
        rng = random.Random(seed)
        start = rng.randrange(0, 1440)
        width = rng.randrange(30, 360)
        interests = rng.sample(self._INTERESTS, k=rng.randrange(3, 7))
        primary = tuple(interests[: rng.randrange(2, min(4, len(interests)) + 1)])
        secondary = tuple(item for item in interests if item not in primary)
        return BehaviorInstance(
            behavior_id=self._id_factory(),
            family=rng.choice(self._FAMILIES),
            active_window_start_minute=start,
            active_window_end_minute=min(1440, start + width),
            session_length_minutes=rng.randrange(3, 65),
            join_propensity=round(rng.uniform(0.0, 0.35), 4),
            reaction_propensity=round(rng.uniform(0.0, 0.65), 4),
            question_propensity=round(rng.uniform(0.0, 0.4), 4),
            answer_propensity=round(rng.uniform(0.0, 0.3), 4),
            noop_propensity=round(rng.uniform(0.1, 0.9), 4),
            new_target_propensity=round(rng.uniform(0.0, 0.5), 4),
            continuation_propensity=round(rng.uniform(0.05, 0.95), 4),
            max_actions_per_episode=rng.randrange(1, 9),
            max_thread_turns=rng.randrange(1, 4),
            languages=(rng.choice(("ru", "en", "mixed")),),
            primary_interests=primary,
            secondary_interests=secondary,
            planner_style=rng.choice(self._PLANNER_STYLES),
            writer_style=rng.choice(self._WRITER_STYLES),
        )

    def generate_cohort(self, count: int) -> list[BehaviorInstance]:
        if count < 0:
            raise ValueError("count must be non-negative")
        cohort: list[BehaviorInstance] = []
        vectors: set[str] = set()
        attempts = 0
        max_attempts = max(100, count * 100)
        while len(cohort) < count:
            attempts += 1
            if attempts > max_attempts:
                raise RuntimeError("unable to generate unique behavior vectors")
            candidate = self._generate_one()
            vector = candidate.normalized_vector()
            if vector in vectors:
                continue
            vectors.add(vector)
            cohort.append(candidate)
        return cohort

    def replan(self, instance: BehaviorInstance, *, plan_epoch: int, now: datetime | None = None) -> BehaviorPlan:
        if plan_epoch <= 0:
            raise ValueError("plan_epoch must be positive")
        current = now or datetime.now(UTC)
        digest = hashlib.sha256(f"{instance.behavior_id}:{plan_epoch}".encode()).digest()
        rng = random.Random(int.from_bytes(digest, "big"))
        weighted_goals = [
            ("read_updates", 0.35),
            ("evaluate_target", 0.12),
            ("join_target", instance.join_propensity),
            ("react_to_post", instance.reaction_propensity),
            ("contribute_discussion", instance.question_propensity),
            ("answer_question", instance.answer_propensity),
            ("comment_on_post", 0.12),
            ("continue_after_answer", instance.continuation_propensity * 0.15),
            ("bot_button", 0.05),
            ("rest", instance.noop_propensity),
        ]
        total = sum(weight for _, weight in weighted_goals)
        pick = rng.uniform(0, total)
        goal = "rest"
        for candidate, weight in weighted_goals:
            pick -= weight
            if pick <= 0:
                goal = candidate
                break
        return BehaviorPlan(
            behavior_id=instance.behavior_id,
            plan_epoch=plan_epoch,
            not_before=current + timedelta(minutes=rng.randrange(1, 180)),
            goal=goal,
        )
