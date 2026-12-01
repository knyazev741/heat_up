"""Aggregate cohort metrics and effectiveness evidence without account labels."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from config import settings
from database import get_db_connection


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denominator = 1 + z * z / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (
        max(0.0, (centre - margin) / denominator),
        min(1.0, (centre + margin) / denominator),
    )


class WarmupCohortAnalyzer:
    """Read-only aggregate evidence for the current experiment assignment."""

    async def report(self, *, experiment_id: str = "warmup_effectiveness_v1") -> dict[str, Any]:
        now = datetime.now(UTC)
        with get_db_connection() as conn:
            arms = conn.execute(
                "SELECT account_id, arm, experiment_id FROM warmup_experiments WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchall()
            actions = conn.execute(
                """
                SELECT account_id, semantic_dedup_key, json_extract(data, '$.action_class') AS action_class,
                       outcome, data, updated_at
                FROM warmup_action_records
                """
            ).fetchall()
            episodes = conn.execute("SELECT account_id, state, lease_expires_at FROM warmup_episode_records").fetchall()
            accounts = conn.execute(
                "SELECT id, is_frozen, is_banned, is_deleted, created_at, unban_date FROM accounts"
            ).fetchall()
            handoffs = conn.execute("SELECT account_id, state FROM warmup_handoffs").fetchall()
            coordinator = conn.execute("SELECT account_id, data FROM warmup_coordinator_state").fetchall()
            programs = conn.execute("SELECT account_id, work_mode FROM warmup_program_records").fetchall()
            signals = conn.execute("SELECT account_id, observed_at FROM warmup_signals").fetchall()
            duplicate_rows = conn.execute(
                """
                SELECT account_id, semantic_dedup_key, COUNT(*) AS count FROM warmup_action_records
                WHERE outcome IN ('succeeded', 'reconciled_success')
                  AND json_extract(data, '$.action_class') != 'bg_read'
                GROUP BY account_id, semantic_dedup_key HAVING COUNT(*) > 1
                """
            ).fetchall()

        by_arm: dict[str, dict[str, Any]] = {}
        account_arm = {row["account_id"]: row["arm"] for row in arms}
        for row in arms:
            by_arm[row["arm"]] = {
                "experiment_arm": row["arm"],
                "accounts": 0,
                "incidents": 0,
                "actions": 0,
                "succeeded": 0,
                "failed": 0,
                "unknown": 0,
                "reads": 0,
                "joins": 0,
                "comments": 0,
                "noop_episodes": 0,
                "incident_interval": [0.0, 0.0],
                "account_days": 0,
                "unknown_age_seconds": 0.0,
                "reconcile_recovery_seconds": 0.0,
                "lease_expired": 0,
                "active_leases": 0,
                "handoff_drains": 0,
                "subscription_lag_seconds": 0.0,
                "mode": "no_work",
            }
        for account in accounts:
            arm = account_arm.get(account["id"])
            if arm not in by_arm:
                continue
            by_arm[arm]["accounts"] += 1
            if account["created_at"]:
                try:
                    created_at = datetime.fromisoformat(account["created_at"])
                    by_arm[arm]["account_days"] += max(1, (now - created_at).days)
                except (TypeError, ValueError):
                    pass
            if account["is_frozen"] or account["is_banned"] or account["is_deleted"]:
                by_arm[arm]["incidents"] += 1
        for episode in episodes:
            arm = account_arm.get(episode["account_id"])
            if arm in by_arm and episode["state"] == "noop":
                by_arm[arm]["noop_episodes"] += 1
            if arm in by_arm and episode["state"] == "running" and episode["lease_expires_at"]:
                if datetime.fromisoformat(episode["lease_expires_at"]) <= now:
                    by_arm[arm]["lease_expired"] += 1
        for action in actions:
            arm = account_arm.get(action["account_id"])
            if arm not in by_arm:
                continue
            metrics = by_arm[arm]
            metrics["actions"] += 1
            if action["outcome"] == "succeeded":
                metrics["succeeded"] += 1
            elif action["outcome"] == "failed":
                metrics["failed"] += 1
            elif action["outcome"] == "unknown":
                metrics["unknown"] += 1
                try:
                    metrics["unknown_age_seconds"] += max(
                        0.0, (now - datetime.fromisoformat(action["updated_at"])).total_seconds()
                    )
                except (TypeError, ValueError):
                    pass
            elif action["outcome"] in {"reconciled_success", "reconciled_failed"}:
                if action["outcome"] == "reconciled_success":
                    metrics["succeeded"] += 1
                else:
                    metrics["failed"] += 1
                try:
                    payload = json.loads(action["data"])
                    metrics["reconcile_recovery_seconds"] += max(
                        0.0,
                        (datetime.fromisoformat(payload["completed_at"]) - datetime.fromisoformat(action["updated_at"])).total_seconds(),
                    )
                except (KeyError, TypeError, ValueError):
                    pass
            if action["action_class"] == "bg_read":
                metrics["reads"] += 1
            elif action["action_class"] == "bg_join":
                metrics["joins"] += 1
            elif action["action_class"] in {"bg_post_comment", "bg_free_chat", "bg_dialog_turn"}:
                metrics["comments"] += 1

        for handoff in handoffs:
            arm = account_arm.get(handoff["account_id"])
            if arm in by_arm and handoff["state"] == "draining":
                by_arm[arm]["handoff_drains"] += 1
        for state in coordinator:
            arm = account_arm.get(state["account_id"])
            if arm in by_arm and json.loads(state["data"]).get("running_origin") is not None:
                by_arm[arm]["active_leases"] += 1
        mode_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for program in programs:
            arm = account_arm.get(program["account_id"])
            if arm in by_arm:
                mode_counts[arm][program["work_mode"]] += 1
        for arm, counts in mode_counts.items():
            by_arm[arm]["mode"] = max(counts, key=counts.get)
        signal_ages: dict[str, float] = defaultdict(float)
        for signal in signals:
            arm = account_arm.get(signal["account_id"])
            if arm in by_arm:
                age = max(0.0, (now - datetime.fromisoformat(signal["observed_at"])).total_seconds())
                signal_ages[arm] = max(signal_ages[arm], age)
        for arm, age in signal_ages.items():
            by_arm[arm]["subscription_lag_seconds"] = age

        for metrics in by_arm.values():
            total = metrics["accounts"]
            incidents = metrics["incidents"]
            metrics["incident_rate"] = incidents / total if total else 0.0
            metrics["incident_interval"] = list(wilson_interval(incidents, total))
            metrics["incident_per_100_operations"] = (
                incidents * 100 / metrics["actions"] if metrics["actions"] else 0.0
            )
            metrics["incident_per_1000_account_days"] = (
                incidents * 1000 / metrics["account_days"] if metrics["account_days"] else 0.0
            )
            arm_name = metrics["experiment_arm"]
            metrics["duplicate_mutation_count"] = sum(
                row["count"] - 1 for row in duplicate_rows if account_arm.get(row["account_id"]) == arm_name
            )
            metrics["policy_version"] = settings.warmup_policy_version

        return {
            "experiment_id": experiment_id,
            "generated_at": now.isoformat(),
            "arms": sorted(by_arm.values(), key=lambda item: item["experiment_arm"]),
            "interpretation": "Aggregate cohort evidence only; not proof of reduced restrictions or external unlinkability.",
        }
