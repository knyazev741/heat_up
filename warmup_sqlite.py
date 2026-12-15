"""SQLite persistence for the approved warmup domain contracts.

Methods are async to preserve the application-use-case interfaces, but execute
synchronous SQLite operations inside the caller's transaction context.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from database import get_db_connection
from ks_api.domain.warmup.errors import (
    WarmupConcurrencyError,
    WarmupDuplicateError,
    WarmupProgramNotFoundError,
)
from ks_core.schema.warmup import (
    BehaviorInstance,
    BehaviorPlan,
    KnowledgeItem,
    ModelAssignment,
    ReadinessDecision,
    WarmupAction,
    WarmupActionOutcome,
    WarmupActionState,
    WarmupConversation,
    WarmupEpisode,
    WarmupEpisodeState,
    WarmupExperimentAssignment,
    WarmupExperimentArm,
    WarmupHandoff,
    WarmupHandoffState,
    WarmupProgram,
    WarmupTarget,
    WarmupTargetObservation,
    WorkAssignment,
    WorkMode,
)


def init_warmup_schema() -> None:
    """Create additive domain tables; no production data is removed."""
    with get_db_connection() as conn:
        schema_ready = None
        if conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'warmup_schema_meta'").fetchone():
            schema_ready = conn.execute("SELECT MAX(version) FROM warmup_schema_meta").fetchone()
        if schema_ready and schema_ready[0] is not None and int(schema_ready[0]) >= 3:
            return
        conn.execute("PRAGMA busy_timeout=120000")
        conn.commit()
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS warmup_schema_meta (version INTEGER NOT NULL, updated_at TEXT NOT NULL)"
        )
        if conn.execute("SELECT version FROM warmup_schema_meta LIMIT 1").fetchone() is None:
            conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS warmup_program_records (
                account_id INTEGER PRIMARY KEY,
                state_version INTEGER NOT NULL,
                work_mode TEXT NOT NULL,
                work_fence INTEGER NOT NULL,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_decision_records (
                decision_id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_behavior_records (
                behavior_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aggregate_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                dedup_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_handoffs (
                handoff_uuid TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL,
                state TEXT NOT NULL,
                data TEXT NOT NULL,
                error TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_work_records (
                work_id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL,
                active INTEGER NOT NULL,
                data TEXT NOT NULL,
                detached_at TEXT
            );
            CREATE TABLE IF NOT EXISTS warmup_episode_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_uuid TEXT NOT NULL UNIQUE,
                account_id INTEGER NOT NULL,
                state TEXT NOT NULL,
                planned_start TEXT NOT NULL,
                planned_end TEXT NOT NULL,
                data TEXT NOT NULL,
                lease_expires_at TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_episode_active_account
            ON warmup_episode_records(account_id) WHERE state IN ('scheduled', 'admitted', 'running');
            CREATE UNIQUE INDEX IF NOT EXISTS idx_handoff_active_account
            ON warmup_handoffs(account_id) WHERE state IN ('attaching', 'draining');
            CREATE INDEX IF NOT EXISTS idx_warmup_episode_due
            ON warmup_episode_records(state, planned_start);
            CREATE TABLE IF NOT EXISTS warmup_action_records (
                action_uuid TEXT PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                episode_id INTEGER NOT NULL,
                account_id INTEGER NOT NULL,
                state TEXT NOT NULL,
                outcome TEXT NOT NULL,
                semantic_dedup_key TEXT NOT NULL,
                context_hash TEXT NOT NULL,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_action_active_semantic
            ON warmup_action_records(account_id, semantic_dedup_key) WHERE state IN ('reserved', 'submitted', 'unknown');
            CREATE INDEX IF NOT EXISTS idx_warmup_action_unknown
            ON warmup_action_records(outcome, updated_at);
            CREATE TABLE IF NOT EXISTS warmup_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                topic_id INTEGER,
                root_message_id INTEGER NOT NULL,
                thread_epoch INTEGER NOT NULL,
                state TEXT NOT NULL,
                context TEXT NOT NULL,
                last_incoming_id INTEGER,
                last_outgoing_id INTEGER,
                turn_count INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(account_id, peer_id, topic_id, root_message_id, thread_epoch)
            );
            CREATE TABLE IF NOT EXISTS warmup_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                peer_type TEXT NOT NULL,
                username TEXT,
                status TEXT NOT NULL,
                language TEXT,
                topics TEXT NOT NULL,
                discussion_allowed INTEGER NOT NULL,
                membership TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(account_id, peer_type, peer_id)
            );
            CREATE TABLE IF NOT EXISTS warmup_knowledge_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version INTEGER NOT NULL,
                topic TEXT NOT NULL,
                locale TEXT NOT NULL,
                content TEXT NOT NULL,
                applicability TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                review_state TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                valid_from TEXT NOT NULL,
                valid_until TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_warmup_knowledge_valid
            ON warmup_knowledge_items(topic, locale, review_state, valid_from, valid_until);
            CREATE TABLE IF NOT EXISTS warmup_full_model_assignments (
                account_id INTEGER PRIMARY KEY,
                planner_profile TEXT NOT NULL,
                writer_profile TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_experiments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL UNIQUE,
                experiment_id TEXT NOT NULL,
                arm TEXT NOT NULL,
                strata TEXT NOT NULL,
                assigned_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_target_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                context TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_warmup_observations_target
            ON warmup_target_observations(account_id, target_id, observed_at);
            CREATE TABLE IF NOT EXISTS warmup_signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                scope TEXT NOT NULL,
                payload TEXT NOT NULL,
                dedup_key TEXT NOT NULL UNIQUE,
                observed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS warmup_behavior_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                behavior_id TEXT NOT NULL,
                plan_epoch INTEGER NOT NULL,
                not_before TEXT NOT NULL,
                goal TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(behavior_id, plan_epoch)
            );
            CREATE TABLE IF NOT EXISTS warmup_subscriptions (
                account_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                subscription_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(account_id, peer_id)
            );
            CREATE TABLE IF NOT EXISTS warmup_shared_posts (
                account_id INTEGER NOT NULL,
                post_message_id INTEGER NOT NULL,
                thread_epoch INTEGER NOT NULL,
                outgoing_message_id INTEGER,
                context TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(account_id, post_message_id, thread_epoch)
            );
            """
        )
        conn.execute("PRAGMA table_info(warmup_targets)")
        if "linked_chat_id" not in {row["name"] for row in conn.execute("PRAGMA table_info(warmup_targets)")}:
            conn.execute("ALTER TABLE warmup_targets ADD COLUMN linked_chat_id INTEGER")
        # Preserve one active owner per channel; duplicates remain as rejected history.
        conn.commit()
        conn.execute(
            """
            WITH ranked AS (
                SELECT id, ROW_NUMBER() OVER (
                    PARTITION BY lower(username)
                    ORDER BY CASE membership WHEN 'joined' THEN 0 ELSE 1 END, id
                ) AS rn
                FROM warmup_targets
                WHERE username IS NOT NULL AND status != 'REJECTED'
            )
            UPDATE warmup_targets
            SET status = 'REJECTED', updated_at = datetime('now')
            WHERE id IN (SELECT id FROM ranked WHERE rn > 1)
            """
        )
        conn.commit()
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_warmup_target_username_unique
            ON warmup_targets(lower(username))
            WHERE username IS NOT NULL AND status != 'REJECTED'
            """
        )
        _backfill_discovered_chats(conn)
        conn.execute("DELETE FROM warmup_schema_meta")
        conn.execute(
            "INSERT INTO warmup_schema_meta (version, updated_at) VALUES (3, datetime('now'))"
        )


def _backfill_discovered_chats(conn: sqlite3.Connection) -> None:
    """Backfill legacy memberships without violating global channel ownership."""
    rows = conn.execute(
        """
        SELECT id, account_id, chat_username, chat_type, is_joined, is_active, discovered_at
        FROM discovered_chats WHERE chat_username IS NOT NULL
        """
    ).fetchall()
    for row in rows:
        username = row["chat_username"]
        other = conn.execute(
            """
            SELECT id FROM warmup_targets
            WHERE lower(username) = lower(?) AND account_id != ? AND status != 'REJECTED'
            LIMIT 1
            """,
            (username, row["account_id"]),
        ).fetchone()
        if other:
            continue
        status = "ELIGIBLE" if row["is_active"] and row["is_joined"] else "DISCOVERED"
        discussion_allowed = bool(row["is_joined"] and row["chat_type"] == "channel")
        membership = "joined" if row["is_joined"] else "not_joined"
        existing = conn.execute(
            """
            SELECT id FROM warmup_targets
            WHERE account_id = ? AND lower(username) = lower(?) AND status != 'REJECTED'
            LIMIT 1
            """,
            (row["account_id"], username),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE warmup_targets
                SET status = ?, discussion_allowed = ?, membership = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (status, int(discussion_allowed), membership, existing["id"]),
            )
            continue
        existing_peer = conn.execute(
            """
            SELECT id FROM warmup_targets
            WHERE account_id = ? AND peer_type = ? AND peer_id = ?
            LIMIT 1
            """,
            (row["account_id"], row["chat_type"], row["id"]),
        ).fetchone()
        if existing_peer:
            conn.execute(
                """
                UPDATE warmup_targets
                SET username = ?, status = ?, discussion_allowed = ?, membership = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (username, status, int(discussion_allowed), membership, existing_peer["id"]),
            )
            continue
        conn.execute(
            """
            INSERT INTO warmup_targets
            (account_id, peer_id, peer_type, username, status, language, topics,
             discussion_allowed, membership, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'ru', '["general"]', ?, ?, ?, datetime('now'))
            """,
            (
                row["account_id"],
                row["id"],
                row["chat_type"],
                username,
                status,
                int(discussion_allowed),
                membership,
                row["discovered_at"],
            ),
        )


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _one(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> sqlite3.Row | None:
    return conn.execute(sql, args).fetchone()


def _many(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    return list(conn.execute(sql, args))


class WarmupProgramRepository:
    async def get_by_account_id(self, account_id: int) -> WarmupProgram | None:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT data FROM warmup_program_records WHERE account_id = ?", (account_id,))
        return WarmupProgram.model_validate_json(row["data"]) if row else None

    async def get_or_raise(self, account_id: int) -> WarmupProgram:
        program = await self.get_by_account_id(account_id)
        if program is None:
            raise WarmupProgramNotFoundError("program_not_found", account_id=account_id)
        return program

    async def create(self, program: WarmupProgram) -> WarmupProgram:
        existing = await self.get_by_account_id(program.account_id)
        if existing is not None:
            raise WarmupDuplicateError("program_already_exists", account_id=program.account_id)
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_program_records
                (account_id, state_version, work_mode, work_fence, data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    program.account_id,
                    program.state_version,
                    program.work_mode.value,
                    program.work_fence,
                    program.model_dump_json(),
                    _now(),
                ),
            )
        return await self.get_or_raise(program.account_id)

    async def save(self, program: WarmupProgram, *, expected_state_version: int) -> WarmupProgram:
        updated_program = program.model_copy(update={"state_version": expected_state_version + 1})
        with get_db_connection() as conn:
            changed = conn.execute(
                """
                UPDATE warmup_program_records
                SET state_version = ?, work_mode = ?, work_fence = ?, data = ?, updated_at = ?
                WHERE account_id = ? AND state_version = ?
                """,
                (
                    updated_program.state_version,
                    updated_program.work_mode.value,
                    updated_program.work_fence,
                    updated_program.model_dump_json(),
                    _now(),
                    updated_program.account_id,
                    expected_state_version,
                ),
            ).rowcount
        if changed != 1:
            raise WarmupConcurrencyError(
                "state_version_conflict",
                account_id=program.account_id,
                expected_state_version=expected_state_version,
            )
        return await self.get_or_raise(program.account_id)

    async def get_attached_work_states(self) -> dict[int, tuple[WorkMode, int]]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                "SELECT account_id, work_mode, work_fence FROM warmup_program_records WHERE work_mode != ?",
                (WorkMode.NO_WORK.value,),
            )
        return {row["account_id"]: (WorkMode(row["work_mode"]), row["work_fence"]) for row in rows}


class WarmupReadinessDecisionRepository:
    async def create(self, *, account_id: int, decision: ReadinessDecision) -> ReadinessDecision:
        with get_db_connection() as conn:
            conn.execute(
                "INSERT INTO warmup_decision_records (decision_id, account_id, data, created_at) VALUES (?, ?, ?, ?)",
                (decision.decision_id, account_id, decision.model_dump_json(), _now()),
            )
        return decision


class WarmupBehaviorProfileRepository:
    async def get_by_id(self, behavior_id: str) -> BehaviorInstance | None:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT data FROM warmup_behavior_records WHERE behavior_id = ?", (behavior_id,))
        return BehaviorInstance.model_validate_json(row["data"]) if row else None

    async def create(self, instance: BehaviorInstance) -> BehaviorInstance:
        with get_db_connection() as conn:
            conn.execute(
                "INSERT INTO warmup_behavior_records (behavior_id, data, created_at) VALUES (?, ?, ?)",
                (instance.behavior_id, instance.model_dump_json(), _now()),
            )
        return instance


class WarmupOutboxRepository:
    async def create(
        self, *, aggregate_id: str, revision: int, event_type: str, payload: dict, dedup_key: str
    ) -> None:
        import json

        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_outbox (aggregate_id, revision, event_type, payload, dedup_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (aggregate_id, revision, event_type, json.dumps(payload, ensure_ascii=False), dedup_key, _now()),
            )


class WarmupHandoffRepository:
    async def get_active(self, account_id: int) -> WarmupHandoff | None:
        with get_db_connection() as conn:
            row = _one(
                conn,
                """
                SELECT data FROM warmup_handoffs
                WHERE account_id = ? AND state IN (?, ?)
                ORDER BY updated_at DESC LIMIT 1
                """,
                (account_id, WarmupHandoffState.ATTACHING.value, WarmupHandoffState.DRAINING.value),
            )
        return WarmupHandoff.model_validate_json(row["data"]) if row else None

    async def get_or_raise(self, handoff_uuid: str) -> WarmupHandoff:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT data FROM warmup_handoffs WHERE handoff_uuid = ?", (handoff_uuid,))
        if row is None:
            raise WarmupProgramNotFoundError("handoff_not_found", handoff_uuid=handoff_uuid)
        return WarmupHandoff.model_validate_json(row["data"])

    async def create(self, handoff: WarmupHandoff) -> WarmupHandoff:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_handoffs (handoff_uuid, account_id, state, data, error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    handoff.handoff_uuid,
                    handoff.account_id,
                    handoff.state.value,
                    handoff.model_dump_json(),
                    handoff.error,
                    _now(),
                ),
            )
        return handoff

    async def update_state(self, handoff_uuid: str, state: WarmupHandoffState, *, error: str | None = None) -> None:
        current = await self.get_or_raise(handoff_uuid)
        current.state = state
        current.error = error
        current.updated_at = datetime.now(UTC)
        with get_db_connection() as conn:
            changed = conn.execute(
                """
                UPDATE warmup_handoffs SET state = ?, data = ?, error = ?, updated_at = ?
                WHERE handoff_uuid = ?
                """,
                (state.value, current.model_dump_json(), error, _now(), handoff_uuid),
            ).rowcount
        if changed != 1:
            raise WarmupProgramNotFoundError("handoff_not_found", handoff_uuid=handoff_uuid)


class WarmupWorkAssignmentRepository:
    async def create(self, assignment: WorkAssignment) -> WorkAssignment:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_work_records (work_id, account_id, active, data, detached_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    assignment.work_id,
                    assignment.account_id,
                    int(assignment.active),
                    assignment.model_dump_json(),
                    assignment.detached_at.isoformat() if assignment.detached_at else None,
                ),
            )
        return assignment

    async def detach(self, work_id: int) -> None:
        current = await self._get(work_id)
        current.active = False
        current.detached_at = datetime.now(UTC)
        with get_db_connection() as conn:
            changed = conn.execute(
                """
                UPDATE warmup_work_records SET active = 0, data = ?, detached_at = ?
                WHERE work_id = ? AND active = 1
                """,
                (current.model_dump_json(), current.detached_at.isoformat(), work_id),
            ).rowcount
        if changed != 1:
            raise WarmupDuplicateError("work_assignment_not_active", work_id=work_id)

    async def _get(self, work_id: int) -> WorkAssignment:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT data FROM warmup_work_records WHERE work_id = ?", (work_id,))
        if row is None:
            raise WarmupDuplicateError("work_assignment_not_active", work_id=work_id)
        return WorkAssignment.model_validate_json(row["data"])


class WarmupEpisodeRepository:
    async def create(self, episode: WarmupEpisode) -> WarmupEpisode:
        with get_db_connection() as conn:
            active = _one(
                conn,
                """
                SELECT id, data FROM warmup_episode_records
                WHERE account_id = ? AND state IN (?, ?, ?) LIMIT 1
                """,
                (
                    episode.account_id,
                    WarmupEpisodeState.SCHEDULED.value,
                    WarmupEpisodeState.ADMITTED.value,
                    WarmupEpisodeState.RUNNING.value,
                ),
            )
            if active:
                existing = WarmupEpisode.model_validate_json(active["data"])
                existing.id = active["id"]
                return existing
            cursor = conn.execute(
                """
                INSERT INTO warmup_episode_records
                (episode_uuid, account_id, state, planned_start, planned_end, data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    episode.episode_uuid,
                    episode.account_id,
                    episode.state.value,
                    episode.planned_start.isoformat(),
                    episode.planned_end.isoformat(),
                    episode.model_dump_json(),
                    _now(),
                ),
            )
            episode.id = cursor.lastrowid
        return episode

    async def get_by_uuid(self, episode_uuid: str) -> WarmupEpisode | None:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT id, data FROM warmup_episode_records WHERE episode_uuid = ?", (episode_uuid,))
        if not row:
            return None
        episode = WarmupEpisode.model_validate_json(row["data"])
        episode.id = row["id"]
        return episode

    async def get_or_raise(self, episode_uuid: str) -> WarmupEpisode:
        episode = await self.get_by_uuid(episode_uuid)
        if episode is None:
            raise WarmupProgramNotFoundError("episode_not_found", episode_uuid=episode_uuid)
        return episode

    async def list_open(self, account_id: int) -> list[WarmupEpisode]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT id, data FROM warmup_episode_records
                WHERE account_id = ? AND state IN (?, ?, ?)
                ORDER BY planned_start
                """,
                (
                    account_id,
                    WarmupEpisodeState.SCHEDULED.value,
                    WarmupEpisodeState.ADMITTED.value,
                    WarmupEpisodeState.RUNNING.value,
                ),
            )
        result = []
        for row in rows:
            episode = WarmupEpisode.model_validate_json(row["data"])
            episode.id = row["id"]
            result.append(episode)
        return result

    async def recover_running(self, *, now: datetime) -> int:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT id, data FROM warmup_episode_records
                WHERE state = ? AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?
                """,
                (WarmupEpisodeState.RUNNING.value, now.isoformat()),
            )
            for row in rows:
                episode = WarmupEpisode.model_validate_json(row["data"])
                episode.state = WarmupEpisodeState.SCHEDULED
                episode.updated_at = datetime.now(UTC)
                conn.execute(
                    "UPDATE warmup_episode_records SET state = ?, data = ?, updated_at = ? WHERE id = ?",
                    (episode.state.value, episode.model_dump_json(), _now(), row["id"]),
                )
        return len(rows)

    async def expire_stale(self, *, now: datetime) -> int:
        states = (
            WarmupEpisodeState.SCHEDULED.value,
            WarmupEpisodeState.ADMITTED.value,
            WarmupEpisodeState.RUNNING.value,
        )
        with get_db_connection() as conn:
            rows = _many(
                conn,
                f"""
                SELECT id, data FROM warmup_episode_records
                WHERE planned_end < ? AND state IN ({','.join('?' * len(states))})
                """,
                (now.isoformat(), *states),
            )
            for row in rows:
                episode = WarmupEpisode.model_validate_json(row["data"])
                episode.state = WarmupEpisodeState.EXPIRED
                episode.reason = "planned_window_expired"
                episode.updated_at = datetime.now(UTC)
                conn.execute(
                    "UPDATE warmup_episode_records SET state = ?, data = ?, updated_at = ? WHERE id = ?",
                    (episode.state.value, episode.model_dump_json(), _now(), row["id"]),
                )
        return len(rows)

    async def mark_noop(self, episode_uuid: str, *, reason: str) -> WarmupEpisode:
        episode = await self.get_or_raise(episode_uuid)
        if episode.state not in {
            WarmupEpisodeState.SCHEDULED,
            WarmupEpisodeState.ADMITTED,
            WarmupEpisodeState.RUNNING,
        }:
            raise WarmupConcurrencyError("episode_noop_conflict", episode_uuid=episode_uuid)
        episode.state = WarmupEpisodeState.NOOP
        episode.reason = reason
        episode.updated_at = datetime.now(UTC)
        with get_db_connection() as conn:
            conn.execute(
                "UPDATE warmup_episode_records SET state = ?, data = ?, updated_at = ? WHERE episode_uuid = ?",
                (episode.state.value, episode.model_dump_json(), _now(), episode_uuid),
            )
        return episode

    async def list_due(self, *, now: datetime, limit: int) -> list[WarmupEpisode]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT id, data FROM warmup_episode_records
                WHERE state IN (?, ?) AND planned_start <= ?
                ORDER BY planned_start LIMIT ?
                """,
                (
                    WarmupEpisodeState.SCHEDULED.value,
                    WarmupEpisodeState.ADMITTED.value,
                    now.isoformat(),
                    limit,
                ),
            )
        result = []
        for row in rows:
            episode = WarmupEpisode.model_validate_json(row["data"])
            episode.id = row["id"]
            result.append(episode)
        return result

    async def transition(self, episode: WarmupEpisode, *, expected_state: WarmupEpisodeState) -> WarmupEpisode:
        with get_db_connection() as conn:
            lease_expires_at = (
                datetime.now(UTC) + timedelta(minutes=15)
            ).isoformat() if episode.state == WarmupEpisodeState.RUNNING else None
            changed = conn.execute(
                """
                UPDATE warmup_episode_records
                SET state = ?, data = ?, lease_expires_at = ?, updated_at = ?
                WHERE episode_uuid = ? AND state = ?
                """,
                (
                    episode.state.value,
                    episode.model_dump_json(),
                    lease_expires_at,
                    _now(),
                    episode.episode_uuid,
                    expected_state.value,
                ),
            ).rowcount
        if changed != 1:
            raise WarmupConcurrencyError("episode_state_conflict", episode_uuid=episode.episode_uuid)
        return await self.get_or_raise(episode.episode_uuid)


class WarmupActionRepository:
    async def text_used(self, *, account_id: int, text: str) -> bool:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                "SELECT data FROM warmup_action_records WHERE account_id = ? AND outcome IN (?, ?)",
                (
                    account_id,
                    WarmupActionOutcome.SUCCEEDED.value,
                    WarmupActionOutcome.RECONCILED_SUCCESS.value,
                ),
            )
        for row in rows:
            data = json.loads(row["data"])
            if (data.get("payload") or {}).get("text") == text:
                return True
        return False

    async def list_open(self, account_id: int) -> list[WarmupAction]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT data FROM warmup_action_records
                WHERE account_id = ? AND state IN (?, ?, ?)
                ORDER BY updated_at
                """,
                (
                    account_id,
                    WarmupActionState.RESERVED.value,
                    WarmupActionState.SUBMITTED.value,
                    WarmupActionState.UNKNOWN.value,
                ),
            )
        return [WarmupAction.model_validate_json(row["data"]) for row in rows]

    async def cancel_reserved(
        self,
        *,
        account_id: int,
        reason: str,
        excluded_action_classes: set[WarmupActionClass] | None = None,
    ) -> int:
        open_actions = await self.list_open(account_id)
        reserved = [
            action
            for action in open_actions
            if action.state == WarmupActionState.RESERVED
            and (not excluded_action_classes or action.action_class not in excluded_action_classes)
        ]
        with get_db_connection() as conn:
            for action in reserved:
                action.state = WarmupActionState.CANCELLED
                action.outcome = WarmupActionOutcome.YIELDED
                action.task_error = {"reason": reason}
                action.completed_at = datetime.now(UTC)
                action.updated_at = datetime.now(UTC)
                conn.execute(
                    """
                    UPDATE warmup_action_records SET state = ?, outcome = ?, data = ?, updated_at = ?
                    WHERE request_id = ? AND state = ?
                    """,
                    (
                        action.state.value,
                        action.outcome.value,
                        action.model_dump_json(),
                        _now(),
                        action.request_id,
                        WarmupActionState.RESERVED.value,
                    ),
                )
        return len(reserved)

    async def get_by_semantic_key(self, *, account_id: int, semantic_dedup_key: str) -> WarmupAction | None:
        with get_db_connection() as conn:
            row = _one(
                conn,
                "SELECT data FROM warmup_action_records WHERE account_id = ? AND semantic_dedup_key = ?",
                (account_id, semantic_dedup_key),
            )
        return WarmupAction.model_validate_json(row["data"]) if row else None

    async def create(self, action: WarmupAction) -> WarmupAction:
        try:
            with get_db_connection() as conn:
                existing = _one(
                    conn,
                    """
                    SELECT data FROM warmup_action_records
                    WHERE account_id = ? AND semantic_dedup_key = ? AND state IN (?, ?, ?)
                    """,
                    (
                        action.account_id,
                        action.semantic_dedup_key,
                        WarmupActionState.RESERVED.value,
                        WarmupActionState.SUBMITTED.value,
                        WarmupActionState.UNKNOWN.value,
                    ),
                )
                if existing:
                    return WarmupAction.model_validate_json(existing["data"])
                conn.execute(
                """
                INSERT INTO warmup_action_records
                (action_uuid, request_id, episode_id, account_id, state, outcome,
                 semantic_dedup_key, context_hash, data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action.action_uuid,
                    action.request_id,
                    action.episode_id,
                    action.account_id,
                    action.state.value,
                    action.outcome.value,
                    action.semantic_dedup_key,
                    action.context_hash,
                    action.model_dump_json(),
                    _now(),
                ),
            )
        except sqlite3.IntegrityError:
            existing = await self.get_by_semantic_key(
                account_id=action.account_id,
                semantic_dedup_key=action.semantic_dedup_key,
            )
            if existing is not None:
                return existing
            raise
        return action

    async def get_by_request_id(self, request_id: str) -> WarmupAction | None:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT data FROM warmup_action_records WHERE request_id = ?", (request_id,))
        return WarmupAction.model_validate_json(row["data"]) if row else None

    async def get_or_raise(self, request_id: str) -> WarmupAction:
        action = await self.get_by_request_id(request_id)
        if action is None:
            raise WarmupProgramNotFoundError("action_not_found", request_id=request_id)
        return action

    async def mark_submitted(self, action: WarmupAction) -> WarmupAction:
        action.state = WarmupActionState.SUBMITTED
        action.submitted_at = action.submitted_at or datetime.now(UTC)
        action.updated_at = datetime.now(UTC)
        with get_db_connection() as conn:
            changed = conn.execute(
                """
                UPDATE warmup_action_records SET state = ?, data = ?, updated_at = ?
                WHERE request_id = ? AND state IN (?, ?)
                """,
                (
                    action.state.value,
                    action.model_dump_json(),
                    _now(),
                    action.request_id,
                    WarmupActionState.RESERVED.value,
                    WarmupActionState.SUBMITTED.value,
                ),
            ).rowcount
        if changed != 1:
            raise WarmupConcurrencyError("action_submit_conflict", request_id=action.request_id)
        return action

    async def list_unknown(self, *, now: datetime, limit: int) -> list[WarmupAction]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT data FROM warmup_action_records
                WHERE outcome = ? AND updated_at <= ? ORDER BY updated_at LIMIT ?
                """,
                (WarmupActionOutcome.UNKNOWN.value, now.isoformat(), limit),
            )
        return [WarmupAction.model_validate_json(row["data"]) for row in rows]

    async def apply_outcome(self, action: WarmupAction) -> WarmupAction:
        action.updated_at = datetime.now(UTC)
        with get_db_connection() as conn:
            changed = conn.execute(
                """
                UPDATE warmup_action_records
                SET state = ?, outcome = ?, data = ?, updated_at = ?
                WHERE request_id = ? AND state IN (?, ?)
                """,
                (
                    action.state.value,
                    action.outcome.value,
                    action.model_dump_json(),
                    _now(),
                    action.request_id,
                    WarmupActionState.SUBMITTED.value,
                    WarmupActionState.UNKNOWN.value,
                ),
            ).rowcount
        if changed != 1:
            raise WarmupConcurrencyError("action_outcome_conflict", request_id=action.request_id)
        return action


class WarmupConversationRepository:
    async def _get(
        self, *, account_id: int, peer_id: int, topic_id: int | None, root_message_id: int, thread_epoch: int
    ) -> sqlite3.Row | None:
        with get_db_connection() as conn:
            return _one(
                conn,
                """
                SELECT * FROM warmup_conversations
                WHERE account_id = ? AND peer_id = ? AND topic_id IS ? AND root_message_id = ? AND thread_epoch = ?
                """,
                (account_id, peer_id, topic_id, root_message_id, thread_epoch),
            )

    def _dto(self, row: sqlite3.Row) -> WarmupConversation:
        import json

        return WarmupConversation(
            id=row["id"],
            account_id=row["account_id"],
            peer_id=row["peer_id"],
            topic_id=row["topic_id"],
            root_message_id=row["root_message_id"],
            thread_epoch=row["thread_epoch"],
            state=row["state"],
            context=json.loads(row["context"]),
            last_incoming_id=row["last_incoming_id"],
            last_outgoing_id=row["last_outgoing_id"],
            turn_count=row["turn_count"],
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def record_incoming(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
        state: str,
        context: dict,
        incoming_message_id: int,
        expires_at: datetime | None = None,
    ) -> WarmupConversation:
        import json

        existing = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        with get_db_connection() as conn:
            if existing:
                conn.execute(
                    """
                    UPDATE warmup_conversations
                    SET state = ?, context = ?, last_incoming_id = ?, turn_count = ?, expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        state,
                        json.dumps(context, ensure_ascii=False),
                        incoming_message_id,
                        existing["turn_count"],
                        expires_at.isoformat() if expires_at else None,
                        _now(),
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO warmup_conversations
                    (account_id, peer_id, topic_id, root_message_id, thread_epoch, state,
                     context, last_incoming_id, turn_count, expires_at, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        account_id,
                        peer_id,
                        topic_id,
                        root_message_id,
                        thread_epoch,
                        state,
                        json.dumps(context, ensure_ascii=False),
                        incoming_message_id,
                        0,
                        expires_at.isoformat() if expires_at else None,
                        _now(),
                        _now(),
                    ),
                )
        row = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        return self._dto(row)

    async def record_outgoing(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
        outgoing_message_id: int | None,
        context: dict,
    ) -> WarmupConversation:
        existing = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        with get_db_connection() as conn:
            if existing:
                conn.execute(
                    """
                    UPDATE warmup_conversations
                    SET state = ?, context = ?, last_outgoing_id = ?, turn_count = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        "AWAITING_REPLY" if outgoing_message_id else "DRAFTED",
                        json.dumps(context, ensure_ascii=False),
                        outgoing_message_id,
                        existing["turn_count"] + 1,
                        _now(),
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO warmup_conversations
                    (account_id, peer_id, topic_id, root_message_id, thread_epoch,
                     state, context, last_outgoing_id, turn_count, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        account_id,
                        peer_id,
                        topic_id,
                        root_message_id,
                        thread_epoch,
                        "AWAITING_REPLY" if outgoing_message_id else "DRAFTED",
                        json.dumps(context, ensure_ascii=False),
                        outgoing_message_id,
                        _now(),
                        _now(),
                    ),
                )
        row = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        return self._dto(row)

    async def is_one_shot_complete(
        self,
        *,
        account_id: int,
        peer_id: int,
        root_message_id: int,
    ) -> bool:
        with get_db_connection() as conn:
            row = _one(
                conn,
                """
                SELECT last_outgoing_id FROM warmup_conversations
                WHERE account_id = ? AND peer_id = ? AND root_message_id = ?
                  AND last_outgoing_id IS NOT NULL LIMIT 1
                """,
                (account_id, peer_id, root_message_id),
            )
        return row is not None

    async def mark_one_shot(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
        outgoing_message_id: int,
        context: dict,
    ) -> WarmupConversation:
        import json

        existing = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        already_completed = await self.is_one_shot_complete(
            account_id=account_id,
            peer_id=peer_id,
            root_message_id=root_message_id,
        )
        if already_completed:
            raise WarmupProgramNotFoundError(
                "one_shot_already_completed", account_id=account_id, root_message_id=root_message_id
            )
        with get_db_connection() as conn:
            if existing:
                conn.execute(
                    """
                    UPDATE warmup_conversations
                    SET state = 'ONE_SHOT_COMPLETE', context = ?, last_outgoing_id = ?, turn_count = 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (json.dumps(context, ensure_ascii=False), outgoing_message_id, _now(), existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO warmup_conversations
                    (account_id, peer_id, topic_id, root_message_id, thread_epoch, state,
                     context, last_outgoing_id, turn_count, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 'ONE_SHOT_COMPLETE', ?, ?, 1, ?, ?)
                    """,
                    (
                        account_id,
                        peer_id,
                        topic_id,
                        root_message_id,
                        thread_epoch,
                        json.dumps(context, ensure_ascii=False),
                        outgoing_message_id,
                        _now(),
                        _now(),
                    ),
                )
        row = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        return self._dto(row)

    async def get_or_raise(self, conversation_id: int) -> WarmupConversation:
        with get_db_connection() as conn:
            row = _one(conn, "SELECT * FROM warmup_conversations WHERE id = ?", (conversation_id,))
        if row is None:
            raise WarmupProgramNotFoundError("conversation_not_found", conversation_id=conversation_id)
        return self._dto(row)


class WarmupTargetRepository:
    def _dto(self, row: sqlite3.Row) -> WarmupTarget:
        import json

        return WarmupTarget(
            id=row["id"],
            account_id=row["account_id"],
            peer_id=row["peer_id"],
            peer_type=row["peer_type"],
            username=row["username"],
            status=row["status"],
            language=row["language"],
            topics=json.loads(row["topics"]),
            discussion_allowed=bool(row["discussion_allowed"]),
            linked_chat_id=row["linked_chat_id"],
            membership=row["membership"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def upsert(self, target: WarmupTarget) -> WarmupTarget:
        import json

        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_targets
                (account_id, peer_id, peer_type, username, status, language, topics,
                 discussion_allowed, linked_chat_id, membership, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, peer_type, peer_id) DO UPDATE SET
                    username = excluded.username,
                    status = excluded.status,
                    language = excluded.language,
                    topics = excluded.topics,
                    discussion_allowed = excluded.discussion_allowed,
                    linked_chat_id = excluded.linked_chat_id,
                    membership = excluded.membership,
                    updated_at = excluded.updated_at
                """,
                (
                    target.account_id,
                    target.peer_id,
                    target.peer_type,
                    target.username,
                    target.status,
                    target.language,
                    json.dumps(target.topics, ensure_ascii=False),
                    int(target.discussion_allowed),
                    target.linked_chat_id,
                    target.membership,
                    _now(),
                    _now(),
                ),
            )
        return await self.get_by_peer(
            account_id=target.account_id,
            peer_type=target.peer_type,
            peer_id=target.peer_id,
        )

    async def get_by_peer(self, *, account_id: int, peer_type: str, peer_id: int) -> WarmupTarget:
        with get_db_connection() as conn:
            row = _one(
                conn,
                "SELECT * FROM warmup_targets WHERE account_id = ? AND peer_type = ? AND peer_id = ?",
                (account_id, peer_type, peer_id),
            )
        if row is None:
            raise WarmupProgramNotFoundError("target_not_found", account_id=account_id, peer_id=peer_id)
        return self._dto(row)

    async def list_eligible(self, *, account_id: int, interest: str | None = None) -> list[WarmupTarget]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                "SELECT * FROM warmup_targets WHERE account_id = ? AND status = 'ELIGIBLE'",
                (account_id,),
            )
        targets = [self._dto(row) for row in rows]
        return targets if interest is None else [target for target in targets if interest in target.topics]

    async def reserved_usernames(self, *, exclude_account_id: int) -> set[str]:
        """Return lowercase channel names already owned by another account."""
        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT DISTINCT lower(username) AS username FROM warmup_targets
                WHERE account_id != ? AND username IS NOT NULL AND status != 'REJECTED'
                """,
                (exclude_account_id,),
            )
        return {row["username"] for row in rows}


class WarmupKnowledgeRepository:
    async def get_approved(self, *, topic: str, locale: str, now: datetime) -> KnowledgeItem:
        with get_db_connection() as conn:
            row = _one(
                conn,
                """
                SELECT * FROM warmup_knowledge_items
                WHERE topic = ? AND locale = ? AND review_state = 'APPROVED'
                  AND valid_from <= ? AND valid_until > ?
                ORDER BY version DESC LIMIT 1
                """,
                (topic, locale, now.isoformat(), now.isoformat()),
            )
        if row is None:
            raise WarmupProgramNotFoundError("approved_knowledge_not_found", topic=topic, locale=locale)
        return KnowledgeItem(
            id=row["id"],
            version=row["version"],
            topic=row["topic"],
            locale=row["locale"],
            content=row["content"],
            applicability=row["applicability"],
            source_ref=row["source_ref"],
            review_state=row["review_state"],
            risk_level=row["risk_level"],
            valid_from=datetime.fromisoformat(row["valid_from"]),
            valid_until=datetime.fromisoformat(row["valid_until"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )


class WarmupModelAssignmentRepository:
    async def get_by_account_id(self, account_id: int) -> ModelAssignment:
        import json

        with get_db_connection() as conn:
            row = _one(
                conn,
                "SELECT planner_profile, writer_profile FROM warmup_full_model_assignments WHERE account_id = ?",
                (account_id,),
            )
        if row is None:
            raise WarmupProgramNotFoundError("model_assignment_not_found", account_id=account_id)
        return ModelAssignment(
            planner=json.loads(row["planner_profile"]),
            writer=json.loads(row["writer_profile"]),
        )

    async def upsert(self, *, account_id: int, assignment: ModelAssignment) -> ModelAssignment:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_full_model_assignments
                (account_id, planner_profile, writer_profile, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    planner_profile = excluded.planner_profile,
                    writer_profile = excluded.writer_profile,
                    updated_at = excluded.updated_at
                """,
                (
                    account_id,
                    assignment.planner.model_dump_json(),
                    assignment.writer.model_dump_json(),
                    _now(),
                ),
            )
        return assignment


class WarmupExperimentRepository:
    async def get_or_assign(
        self,
        *,
        account_id: int,
        experiment_id: str,
        arm: WarmupExperimentArm,
        strata: dict,
        assigned_at: datetime,
    ) -> WarmupExperimentAssignment:
        import json

        with get_db_connection() as conn:
            existing = _one(conn, "SELECT * FROM warmup_experiments WHERE account_id = ?", (account_id,))
            if existing:
                if existing["experiment_id"] != experiment_id or existing["arm"] != arm.value:
                    raise WarmupDuplicateError(
                        "experiment_assignment_conflict",
                        account_id=account_id,
                        existing_arm=existing["arm"],
                        requested_arm=arm.value,
                    )
                return WarmupExperimentAssignment(
                    id=existing["id"],
                    account_id=account_id,
                    experiment_id=existing["experiment_id"],
                    arm=WarmupExperimentArm(existing["arm"]),
                    strata=json.loads(existing["strata"]),
                    assigned_at=datetime.fromisoformat(existing["assigned_at"]),
                )
            cursor = conn.execute(
                """
                INSERT INTO warmup_experiments (account_id, experiment_id, arm, strata, assigned_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    account_id,
                    experiment_id,
                    arm.value,
                    json.dumps(strata, ensure_ascii=False),
                    assigned_at.isoformat(),
                ),
            )
        return WarmupExperimentAssignment(
            id=cursor.lastrowid,
            account_id=account_id,
            experiment_id=experiment_id,
            arm=arm,
            strata=strata,
            assigned_at=assigned_at,
        )


class WarmupTargetObservationRepository:
    async def create(
        self, *, account_id: int, target_id: int, context: dict, observed_at: datetime
    ) -> WarmupTargetObservation:
        import json

        with get_db_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO warmup_target_observations
                (account_id, target_id, context, observed_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    account_id,
                    target_id,
                    json.dumps(context, ensure_ascii=False),
                    observed_at.isoformat(),
                    _now(),
                ),
            )
        return WarmupTargetObservation(
            id=cursor.lastrowid,
            account_id=account_id,
            target_id=target_id,
            context=context,
            observed_at=observed_at,
            created_at=datetime.now(UTC),
        )

    async def list_for_target(
        self, *, account_id: int, target_id: int, limit: int = 20
    ) -> list[WarmupTargetObservation]:
        import json

        with get_db_connection() as conn:
            rows = _many(
                conn,
                """
                SELECT * FROM warmup_target_observations
                WHERE account_id = ? AND target_id = ? ORDER BY observed_at DESC LIMIT ?
                """,
                (account_id, target_id, limit),
            )
        return [
            WarmupTargetObservation(
                id=row["id"],
                account_id=row["account_id"],
                target_id=row["target_id"],
                context=json.loads(row["context"]),
                observed_at=datetime.fromisoformat(row["observed_at"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]


class WarmupSignalRepository:
    async def create_if_new(
        self,
        *,
        account_id: int,
        source: str,
        scope: str,
        payload: dict,
        dedup_key: str,
        observed_at: datetime,
    ) -> bool:
        import json

        try:
            with get_db_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO warmup_signals
                    (account_id, source, scope, payload, dedup_key, observed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        account_id,
                        source,
                        scope,
                        json.dumps(payload, ensure_ascii=False),
                        dedup_key,
                        observed_at.isoformat(),
                    ),
                )
        except sqlite3.IntegrityError:
            return False
        return True


class WarmupBehaviorPlanRepository:
    async def create(self, plan: BehaviorPlan) -> BehaviorPlan:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_behavior_plans (behavior_id, plan_epoch, not_before, goal, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (plan.behavior_id, plan.plan_epoch, plan.not_before.isoformat(), plan.goal, _now()),
            )
        return plan

    async def latest(self, behavior_id: str) -> BehaviorPlan | None:
        with get_db_connection() as conn:
            row = _one(
                conn,
                """
                SELECT plan_epoch, not_before, goal FROM warmup_behavior_plans
                WHERE behavior_id = ? ORDER BY plan_epoch DESC LIMIT 1
                """,
                (behavior_id,),
            )
        if row is None:
            return None
        return BehaviorPlan(
            behavior_id=behavior_id,
            plan_epoch=row["plan_epoch"],
            not_before=datetime.fromisoformat(row["not_before"]),
            goal=row["goal"],
        )


class WarmupSubscriptionRepository:
    async def ensure(self, *, account_id: int, peer_id: int, subscription_id: str) -> None:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO warmup_subscriptions
                (account_id, peer_id, subscription_id, status, created_at, updated_at)
                VALUES (?, ?, ?, 'ACTIVE', ?, ?)
                ON CONFLICT(account_id, peer_id) DO UPDATE SET
                    subscription_id = excluded.subscription_id,
                    status = 'ACTIVE', updated_at = excluded.updated_at
                """,
                (account_id, peer_id, subscription_id, _now(), _now()),
            )

    async def list(self, *, account_id: int) -> list[dict[str, Any]]:
        with get_db_connection() as conn:
            rows = _many(
                conn,
                "SELECT peer_id, subscription_id, status FROM warmup_subscriptions WHERE account_id = ? AND status = 'ACTIVE'",
                (account_id,),
            )
        return [dict(row) for row in rows]
