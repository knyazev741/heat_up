"""Cohort aggregate metrics and confidence interval checks."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

import database
from cohort_analysis import WarmupCohortAnalyzer, wilson_interval
from ks_core.schema.warmup import (
    WarmupAction,
    WarmupActionClass,
    WarmupActionOrigin,
    WarmupActionOutcome,
    WarmupActionState,
)
from warmup_sqlite import WarmupActionRepository


def test_wilson_interval_handles_empty_and_shrinks_with_evidence() -> None:
    assert wilson_interval(0, 0) == (0.0, 0.0)
    small = wilson_interval(1, 2)
    large = wilson_interval(50, 100)
    assert small[0] < 0.5 < small[1]
    assert large[0] < 0.5 < large[1]
    assert (large[1] - large[0]) < (small[1] - small[0])


@pytest.mark.asyncio
async def test_cohort_report_is_aggregate_and_contains_intervals(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute("INSERT INTO accounts (id, session_id, phone_number) VALUES (1, 'one', 'test')")
        conn.execute("INSERT INTO accounts (id, session_id, phone_number, is_frozen) VALUES (2, 'two', 'test', 1)")
        conn.execute(
            "INSERT INTO warmup_experiments (account_id, experiment_id, arm, strata, assigned_at) VALUES (1, 'warmup_effectiveness_v1', 'control', '{}', ?)",
            (datetime.now(UTC).isoformat(),),
        )
        conn.execute(
            "INSERT INTO warmup_experiments (account_id, experiment_id, arm, strata, assigned_at) VALUES (2, 'warmup_effectiveness_v1', 'community', '{}', ?)",
            (datetime.now(UTC).isoformat(),),
        )
        conn.execute(
            """
            INSERT INTO warmup_episode_records
            (episode_uuid, account_id, state, planned_start, planned_end, data, updated_at)
            VALUES ('noop-1', 1, 'noop', ?, ?, '{}', ?)
            """,
            (datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
        )

    now = datetime.now(UTC)
    await WarmupActionRepository().create(
        WarmupAction(
            action_uuid="a1",
            episode_id=1,
            account_id=1,
            request_id="a1",
            origin=WarmupActionOrigin.WARMUP,
            action_class=WarmupActionClass.BG_READ,
            state=WarmupActionState.SUCCEEDED,
            outcome=WarmupActionOutcome.SUCCEEDED,
            semantic_dedup_key="read-1",
            target={},
            payload={},
            context_hash="ctx",
            not_before=now,
            deadline=now,
            created_at=now,
            updated_at=now,
        )
    )

    report = await WarmupCohortAnalyzer().report()
    assert report["experiment_id"] == "warmup_effectiveness_v1"
    assert "not proof" in report["interpretation"]
    arms = {arm["experiment_arm"]: arm for arm in report["arms"]}
    assert arms["control"]["noop_episodes"] == 1
    assert arms["control"]["succeeded"] == 1
    assert arms["community"]["incidents"] == 1
    assert arms["community"]["incident_rate"] == 1.0
    assert arms["community"]["incident_interval"][0] < 1.0
    assert "account_id" not in arms["control"]
