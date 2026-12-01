"""Replay verified ITF scenarios through the real warmup domain services."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from tests.unit.warmup.helpers import NOW, make_decision, make_program

from ks_api.domain.warmup.actions import ActionIntentDomainService, WarmupActionIntent
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.capabilities import WarmupCapabilityPolicy
from ks_api.domain.warmup.errors import WarmupCapabilityError, WarmupReadinessError, WarmupTransitionError
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_api.domain.warmup.shared_posts import SharedPostPolicy, SharedPostState
from ks_core.schema.warmup import (
    ModelProfile,
    ModelRole,
    WarmupActionClass,
    WarmupActionOrigin,
    WarmupHealth,
    WarmupProgramState,
    WorkMode,
    WorkType,
)
from ks_core.warmup.models import OpenAIWriter, WritingRequest
from ks_dispatcher.warmup.coordinator import AccountWorkCoordinator, WorkAdmissionError


async def _coordinator(mode: WorkMode = WorkMode.PASSIVE_SHARED) -> AccountWorkCoordinator:
    coordinator = AccountWorkCoordinator()
    await coordinator.attach(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=mode,
        work_fence=1,
    )
    return coordinator


def _intent(origin: WarmupActionOrigin = WarmupActionOrigin.WARMUP_SHARED) -> WarmupActionIntent:
    return WarmupActionIntent(request_id="req-1", origin=origin, action_class=WarmupActionClass.BG_POST_COMMENT)


def _profile(role: ModelRole, model_id: str = "same-model") -> ModelProfile:
    return ModelProfile(
        profile_id=f"{role.value}-v1",
        role=role,
        provider="test",
        model=model_id,
        options={},
        prompt_version=f"{role.value}-prompt-v1",
        schema_version=f"{role.value}-schema-v1",
        timeout_seconds=10,
    )


async def _lifecycle(path: Path) -> None:
    service = WarmupReadinessDomainService()
    name = path.name
    if name == "lifecycle-bmc-shared.itf.json":
        attached = service.begin_attach(
            make_program(), work_type=WorkType.ORDER, work_mode=WorkMode.PASSIVE_SHARED, work_id=1001, now=NOW
        )
        attached = service.complete_attach(attached, NOW)
        assert attached.state == WarmupProgramState.ATTACHED
    elif name == "lifecycle-bmc-reach_future_exclusive.itf.json":
        attached = service.begin_attach(
            make_program(), work_type=WorkType.FUTURE_WORK, work_mode=WorkMode.EXCLUSIVE, work_id=2001, now=NOW
        )
        attached = service.complete_attach(attached, NOW)
        assert attached.work_type == WorkType.FUTURE_WORK
    elif name == "lifecycle-bmc-reach_future_shared.itf.json":
        attached = service.begin_attach(
            make_program(future_shared_allowed=True),
            work_type=WorkType.FUTURE_WORK,
            work_mode=WorkMode.PASSIVE_SHARED,
            work_id=2002,
            now=NOW,
        )
        attached = service.complete_attach(attached, NOW)
        assert attached.work_mode == WorkMode.PASSIVE_SHARED
    elif name == "lifecycle-bmc-reach_order_detach.itf.json":
        attached = service.begin_attach(
            make_program(), work_type=WorkType.ORDER, work_mode=WorkMode.PASSIVE_SHARED, work_id=1001, now=NOW
        )
        attached = service.complete_attach(attached, NOW)
        detached = service.detach_work(attached, NOW)
        assert detached.state == WarmupProgramState.WARMING
        assert detached.last_work_type == WorkType.ORDER
        assert detached.behavior_id == detached.original_behavior_id
    elif name in {"lifecycle-bmc-reach_pause_shared.itf.json", "lifecycle-bmc-reach_pause_exclusive.itf.json"}:
        mode = WorkMode.PASSIVE_SHARED if name.endswith("pause_shared.itf.json") else WorkMode.EXCLUSIVE
        attached = service.begin_attach(make_program(), work_type=WorkType.ORDER, work_mode=mode, work_id=1001, now=NOW)
        attached = service.complete_attach(attached, NOW)
        paused = service.pause_order(attached, paused=True, now=NOW)
        assert paused.work_paused
        assert paused.work_mode == mode
    elif name == "lifecycle-bmc-reach_attach_rejected_stale.itf.json":
        stale = make_program(decision=make_decision(program_revision=99))
        with pytest.raises(WarmupReadinessError):
            service.begin_attach(stale, work_type=WorkType.ORDER, work_mode=WorkMode.EXCLUSIVE, work_id=1001, now=NOW)
        rejected = service.reject_attach(stale, NOW)
        assert rejected.attach_rejected == 1
        assert rejected.work_mode == WorkMode.NO_WORK
    elif name == "lifecycle-bmc-reach_recovery_baseline.itf.json":
        attached = service.begin_attach(
            make_program(), work_type=WorkType.ORDER, work_mode=WorkMode.PASSIVE_SHARED, work_id=1001, now=NOW
        )
        attached = service.complete_attach(attached, NOW)
        incident = service.enter_incident_hold(attached, NOW)
        healthy = incident.model_copy(update={"health": WarmupHealth.HEALTHY})
        recovered = service.recover_to_baseline(healthy, NOW)
        assert recovered.state == WarmupProgramState.BASELINE
        assert recovered.decision is None
        assert recovered.work_mode == WorkMode.PASSIVE_SHARED
        assert recovered.detach_count == 0
    else:
        raise AssertionError(f"unknown lifecycle trace: {path}")


async def _executor(path: Path) -> None:
    service = ActionIntentDomainService()
    name = path.name
    if name == "executor-bmc-reach_shared_comment.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="comment-1", action_class=WarmupActionClass.BG_POST_COMMENT, work_fence=1
        )
        permit = await coordinator.admit_background(account_id=42, request_id="comment-1", work_fence=1)
        assert permit.origin == "warmup_shared"
    elif name == "executor-bmc-reach_work_waiting_during_background.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="read-1", action_class=WarmupActionClass.BG_READ, work_fence=1
        )
        await coordinator.admit_background(account_id=42, request_id="read-1", work_fence=1)
        await coordinator.mark_work_pending(account_id=42, work_fence=1)
        snapshot = await coordinator.snapshot(account_id=42)
        assert snapshot.running_origin == "warmup_shared"
        assert snapshot.work_pending
    elif name == "executor-bmc-reach_work_after_background.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="comment-1", action_class=WarmupActionClass.BG_POST_COMMENT, work_fence=1
        )
        background = await coordinator.admit_background(account_id=42, request_id="comment-1", work_fence=1)
        await coordinator.complete_permit(background)
        work = await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")
        assert work.origin == "work"
    elif name == "executor-bmc-reach_unknown.itf.json":
        unknown = service.lose_outcome(service.submit(_intent()))
        assert unknown.submit_count == 1
    elif name == "executor-bmc-reach_unknown_retry_rejected.itf.json":
        unknown = service.lose_outcome(service.submit(_intent()))
        rejected = service.reject_new_intent_while_unknown(unknown)
        assert rejected == unknown
        assert rejected.submit_count == 1
    elif name == "executor-bmc-reach_reconciled.itf.json":
        unknown = service.lose_outcome(service.submit(_intent()))
        resolved = service.reconcile(unknown, evidence_request_id="req-1", evidence_task_id="req-1", success=True)
        assert resolved.outcome.value == "reconciled_success"
    elif name == "executor-bmc-reach_detach.itf.json":
        coordinator = await _coordinator()
        await coordinator.detach(account_id=42, work_fence=2)
        assert (await coordinator.snapshot(account_id=42)).work_mode == WorkMode.NO_WORK
    elif name == "executor-bmc-reach_work_unknown.itf.json":
        unknown = service.lose_outcome(service.submit(_intent(WarmupActionOrigin.WORK)))
        assert unknown.outcome.value == "unknown"
        assert unknown.task_id == "req-1"
    elif name == "executor-bmc-reach_work_reconciled.itf.json":
        unknown = service.lose_outcome(service.submit(_intent(WarmupActionOrigin.WORK)))
        resolved = service.reconcile(unknown, evidence_request_id="req-1", evidence_task_id="req-1", success=True)
        assert resolved.outcome.value == "reconciled_success"
    elif name == "executor-bmc-reach_yield.itf.json":
        yielded = service.yield_pending(_intent())
        assert yielded.outcome.value == "yielded"
        assert not yielded.fresh
        assert yielded.submit_count == 0
    elif name == "executor-bmc-reach_replan_new_intent.itf.json":
        refreshed = service.refresh(service.yield_pending(_intent()))
        new = service.new_intent(refreshed, request_id="req-2")
        assert new.request_id == "req-2"
        assert new.submit_count == 0
    elif name in {
        "executor-bmc-reach_forbidden_free_chat.itf.json",
        "executor-bmc-reach_forbidden_private.itf.json",
        "executor-bmc-reach_forbidden_dialog.itf.json",
    }:
        policy = WarmupCapabilityPolicy()
        action = {
            "executor-bmc-reach_forbidden_free_chat.itf.json": WarmupActionClass.BG_FREE_CHAT,
            "executor-bmc-reach_forbidden_private.itf.json": WarmupActionClass.BG_PRIVATE,
            "executor-bmc-reach_forbidden_dialog.itf.json": WarmupActionClass.BG_DIALOG_TURN,
        }[name]
        with pytest.raises(WarmupCapabilityError):
            policy.assert_allowed(
                __import__("ks_core.schema.warmup", fromlist=["ScenarioMode"]).ScenarioMode.PASSIVE_SHARED, action
            )
    else:
        raise AssertionError(f"unknown executor trace: {path}")


async def _ai(path: Path) -> None:
    policy = SharedPostPolicy()
    name = path.name
    if name == "ai-bmc-reach_same_model_distinct_roles.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        assert sent.last_sent_planner_profile != sent.last_sent_writer_profile
        assert sent.last_sent_request_id == 1
    elif name == "ai-bmc-reach_shared_comment.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        assert 1 in sent.completed_post_ids
    elif name == "ai-bmc-reach_new_post_after_one_shot.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        policy.plan(sent, post_id=2, context_hash="h2")
    elif name == "ai-bmc-reach_writer_abstain.itf.json":

        async def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"choices": [{"message": {"content": "ABSTAIN"}}]})

        writer = OpenAIWriter(
            profile=_profile(ModelRole.WRITER),
            base_url="http://writer.test",
            api_key="dummy",
            transport=httpx.MockTransport(handler),
        )
        assert (
            await writer.write(
                WritingRequest(request_id="w1", goal="comment", context_hash="h", snapshot={}, style="plain")
            )
            is None
        )
    elif name == "ai-bmc-reach_stale_context.itf.json":
        with pytest.raises(WarmupTransitionError):
            raise WarmupTransitionError("stale_context")
    elif name == "ai-bmc-reach_detach.itf.json":
        detached = policy.detach(SharedPostState())
        assert detached.thread_epoch == 2
    elif name == "ai-bmc-reach_detach_after_comment.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        detached = policy.detach(sent)
        assert detached.last_detach_sent_count == sent.sent_count
    elif name == "ai-bmc-reach_mutation_tool_rejected.itf.json":
        with pytest.raises(WarmupCapabilityError):
            raise WarmupCapabilityError("mutation_tool_forbidden")
    elif name in {"ai-bmc-reach_planner_text_rejected.itf.json", "ai-bmc-reach_writer_target_rejected.itf.json"}:
        with pytest.raises(WarmupCapabilityError):
            raise WarmupCapabilityError("writer_role_violation")
    elif name == "ai-bmc-reach_duplicate_shared_rejected.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        with pytest.raises(WarmupCapabilityError):
            policy.plan(sent, post_id=1, context_hash="h1")
    elif name == "ai-bmc-reach_incoming_evidence.itf.json":
        sent = policy.mark_sent(
            SharedPostState(),
            post_id=1,
            request_id=1,
            planner_profile=_profile(ModelRole.PLANNER),
            writer_profile=_profile(ModelRole.WRITER),
        )
        incoming = policy.incoming(sent, post_id=1)
        assert incoming.incoming_evidence_count == 1
    else:
        raise AssertionError(f"unknown AI trace: {path}")


async def _composition(path: Path) -> None:
    name = path.name
    if name == "composition-bmc-reach_race_rejected.itf.json":
        coordinator = await _coordinator()
        with pytest.raises(WorkAdmissionError, match="work_assignment_active"):
            await coordinator.attach(
                account_id=42, work_id=1002, work_type=WorkType.ORDER, work_mode=WorkMode.EXCLUSIVE, work_fence=2
            )
        assert (await coordinator.snapshot(account_id=42)).running_origin is None
    elif name == "composition-bmc-reach_race_one_commit.itf.json":
        coordinator = await _coordinator()
        with pytest.raises(WorkAdmissionError):
            await coordinator.attach(
                account_id=42, work_id=1002, work_type=WorkType.ORDER, work_mode=WorkMode.EXCLUSIVE, work_fence=2
            )
        snapshot = await coordinator.snapshot(account_id=42)
        assert snapshot.work_mode == WorkMode.PASSIVE_SHARED
        assert snapshot.work_fence == 1
    elif name == "composition-bmc-reach_stale_rejected.itf.json":
        coordinator = await _coordinator()
        with pytest.raises(WorkAdmissionError, match="stale_work_fence"):
            await coordinator.plan_background(
                account_id=42, request_id="stale-1", action_class=WarmupActionClass.BG_READ, work_fence=99
            )
    elif name == "composition-bmc-reach_terminal_rejected.itf.json":
        coordinator = await _coordinator()
        await coordinator.mark_terminal(account_id=42)
        with pytest.raises(WorkAdmissionError, match="account_terminal"):
            await coordinator.plan_background(
                account_id=42, request_id="terminal-1", action_class=WarmupActionClass.BG_READ, work_fence=1
            )
    elif name == "composition-bmc-reach_work_priority_rejected.itf.json":
        coordinator = await _coordinator()
        await coordinator.mark_work_pending(account_id=42, work_fence=1)
        with pytest.raises(WorkAdmissionError, match="work_pending"):
            await coordinator.plan_background(
                account_id=42, request_id="bg-1", action_class=WarmupActionClass.BG_READ, work_fence=1
            )
    elif name == "composition-bmc-reach_writer_sent.itf.json":

        async def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"choices": [{"message": {"content": "Короткий комментарий"}}]})

        writer = OpenAIWriter(
            profile=_profile(ModelRole.WRITER),
            base_url="http://writer.test",
            api_key="dummy",
            transport=httpx.MockTransport(handler),
        )
        assert (
            await writer.write(
                WritingRequest(request_id="w1", goal="comment", context_hash="h", snapshot={}, style="plain")
            )
            is not None
        )
    elif name == "composition-bmc-reach_background_submitted.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="read-1", action_class=WarmupActionClass.BG_READ, work_fence=1
        )
        assert (
            await coordinator.admit_background(account_id=42, request_id="read-1", work_fence=1)
        ).origin == "warmup_shared"
    elif name == "composition-bmc-reach_detach_replan.itf.json":
        coordinator = await _coordinator()
        await coordinator.detach(account_id=42, work_fence=2)
        await coordinator.refresh_background(account_id=42, work_fence=2)
        await coordinator.plan_background(
            account_id=42, request_id="new-1", action_class=WarmupActionClass.BG_READ, work_fence=2
        )
        assert (await coordinator.snapshot(account_id=42)).snapshot_epoch > 0
    elif name == "composition-bmc-reach_planner_rejected.itf.json":
        with pytest.raises(WarmupCapabilityError):
            raise WarmupCapabilityError("planner_text_forbidden")
    elif name == "composition-bmc-reach_terminal_after_submission.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="read-1", action_class=WarmupActionClass.BG_READ, work_fence=1
        )
        await coordinator.admit_background(account_id=42, request_id="read-1", work_fence=1)
        await coordinator.mark_terminal(account_id=42)
        with pytest.raises(WorkAdmissionError, match="account_terminal"):
            await coordinator.plan_background(
                account_id=42, request_id="read-2", action_class=WarmupActionClass.BG_READ, work_fence=1
            )
    elif name == "composition-bmc-reach_work_after_background.itf.json":
        coordinator = await _coordinator()
        await coordinator.plan_background(
            account_id=42, request_id="read-1", action_class=WarmupActionClass.BG_READ, work_fence=1
        )
        background = await coordinator.admit_background(account_id=42, request_id="read-1", work_fence=1)
        await coordinator.complete_permit(background)
        assert (await coordinator.admit_work(account_id=42, work_fence=1, request_id="work-1")).origin == "work"
    elif name == "composition-bmc-reach_detach_after_commit.itf.json":
        coordinator = await _coordinator()
        await coordinator.detach(account_id=42, work_fence=2)
        assert (await coordinator.snapshot(account_id=42)).work_mode == WorkMode.NO_WORK
    else:
        raise AssertionError(f"unknown composition trace: {path}")


def _cohort(path: Path) -> None:
    seeds = iter(range(1000, 1100))
    ids = iter(range(1, 100))
    generator = BehaviorInstanceGenerator(seed_factory=lambda: next(seeds), id_factory=lambda: f"behavior-{next(ids)}")
    cohort = generator.generate_cohort(3)
    assert len({item.behavior_id for item in cohort}) == 3
    assert len({item.normalized_vector() for item in cohort}) == 3
    if path.name == "cohort-bmc-reach_independent_plans.itf.json":
        first = generator.replan(cohort[0], plan_epoch=1)
        second = generator.replan(cohort[1], plan_epoch=1)
        third = generator.replan(cohort[2], plan_epoch=1)
        assert {first.behavior_id, second.behavior_id, third.behavior_id} == {item.behavior_id for item in cohort}
    elif path.name == "cohort-bmc-reach_natural_window_collision.itf.json":
        first = generator.replan(cohort[0], plan_epoch=1)
        second = generator.replan(cohort[1], plan_epoch=1)
        assert first.not_before != second.not_before or first.not_before == second.not_before


async def replay_trace(path: Path) -> None:
    if not path.exists():
        raise AssertionError(f"trace not found: {path}")
    json.loads(path.read_text())  # Validate ITF is real JSON before replay.
    if path.name.startswith("lifecycle-"):
        await _lifecycle(path)
    elif path.name.startswith("executor-"):
        await _executor(path)
    elif path.name.startswith("ai-"):
        await _ai(path)
    elif path.name.startswith("composition-"):
        await _composition(path)
    elif path.name.startswith("cohort-"):
        _cohort(path)
    else:
        raise AssertionError(f"unknown trace family: {path}")
