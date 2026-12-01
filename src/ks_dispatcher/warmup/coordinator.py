"""Single-account work/background executor with explicit fences and yielding."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from ks_core.schema.warmup import ScenarioMode, WarmupActionClass, WorkMode, WorkType
from ks_core.warmup.capabilities import is_action_allowed


class WorkAdmissionError(Exception):
    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


@dataclass(frozen=True)
class WorkPermit:
    account_id: int
    request_id: str
    origin: str
    work_fence: int
    snapshot_epoch: int


@dataclass
class _PlannedAction:
    request_id: str
    action_class: WarmupActionClass
    work_fence: int
    snapshot_epoch: int


@dataclass
class _AccountRuntime:
    work_mode: WorkMode = WorkMode.NO_WORK
    work_type: WorkType = WorkType.NO_WORK_TYPE
    work_id: int | None = None
    work_fence: int = 0
    work_pending: bool = False
    pending_request_id: str | None = None
    running_origin: str | None = None
    running_request_id: str | None = None
    snapshot_epoch: int = 0
    terminal: bool = False
    planned: dict[str, _PlannedAction] = field(default_factory=dict)
    used_request_ids: set[str] = field(default_factory=set)
    yielded_request_ids: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class CoordinatorSnapshot:
    work_mode: WorkMode
    work_type: WorkType
    work_fence: int
    work_pending: bool
    running_origin: str | None
    snapshot_epoch: int
    planned_count: int
    yielded_request_ids: frozenset[str]


class AccountWorkCoordinator:
    def __init__(self) -> None:
        self._accounts: dict[int, _AccountRuntime] = {}
        self._lock = asyncio.Lock()

    def _account(self, account_id: int) -> _AccountRuntime:
        if account_id not in self._accounts:
            self._accounts[account_id] = _AccountRuntime()
        return self._accounts[account_id]

    @staticmethod
    def _yield_planned(account: _AccountRuntime) -> None:
        account.yielded_request_ids.update(account.planned)
        account.planned.clear()
        account.snapshot_epoch += 1

    async def attach(
        self,
        *,
        account_id: int,
        work_id: int,
        work_type: WorkType,
        work_mode: WorkMode,
        work_fence: int,
    ) -> None:
        async with self._lock:
            account = self._account(account_id)
            if account.terminal:
                raise WorkAdmissionError("account_terminal")
            if account.running_origin is not None:
                raise WorkAdmissionError("work_active")
            if account.work_mode != WorkMode.NO_WORK:
                if (
                    account.work_id == work_id
                    and account.work_type == work_type
                    and account.work_mode == work_mode
                    and account.work_fence == work_fence
                ):
                    return
                raise WorkAdmissionError("work_assignment_active")
            if work_fence <= account.work_fence:
                raise WorkAdmissionError("stale_work_fence")
            self._yield_planned(account)
            account.work_mode = work_mode
            account.work_type = work_type
            account.work_id = work_id
            account.work_fence = work_fence

    async def detach(self, *, account_id: int, work_fence: int) -> None:
        async with self._lock:
            account = self._account(account_id)
            if account.running_origin is not None or account.work_pending:
                raise WorkAdmissionError("work_active")
            if work_fence <= account.work_fence:
                raise WorkAdmissionError("stale_work_fence")
            self._yield_planned(account)
            account.work_mode = WorkMode.NO_WORK
            account.work_type = WorkType.NO_WORK_TYPE
            account.work_id = None
            account.work_fence = work_fence

    async def mark_work_pending(self, *, account_id: int, work_fence: int, request_id: str | None = None) -> None:
        async with self._lock:
            account = self._account(account_id)
            self._assert_current(account, work_fence)
            if account.work_mode == WorkMode.NO_WORK:
                raise WorkAdmissionError("work_assignment_required")
            self._yield_planned(account)
            account.work_pending = True
            account.pending_request_id = request_id

    async def yield_work_pending(self, *, account_id: int, request_id: str | None = None) -> None:
        async with self._lock:
            account = self._account(account_id)
            if request_id is not None and account.pending_request_id not in (None, request_id):
                return
            account.work_pending = False
            account.pending_request_id = None

    async def admit_work(self, *, account_id: int, work_fence: int, request_id: str) -> WorkPermit:
        async with self._lock:
            account = self._account(account_id)
            self._assert_current(account, work_fence)
            if account.work_mode == WorkMode.NO_WORK:
                raise WorkAdmissionError("work_assignment_required")
            if request_id in account.used_request_ids:
                raise WorkAdmissionError("duplicate_intent")
            self._yield_planned(account)
            if account.running_origin is not None:
                raise WorkAdmissionError("executor_busy")
            account.work_pending = False
            account.pending_request_id = None
            account.running_origin = "work"
            account.running_request_id = request_id
            account.used_request_ids.add(request_id)
            return WorkPermit(account_id, request_id, "work", work_fence, account.snapshot_epoch)

    async def plan_background(
        self,
        *,
        account_id: int,
        request_id: str,
        action_class: WarmupActionClass,
        work_fence: int,
    ) -> None:
        async with self._lock:
            account = self._account(account_id)
            self._assert_current(account, work_fence)
            if account.work_pending:
                self._yield_planned(account)
                raise WorkAdmissionError("work_pending")
            mode = (
                ScenarioMode.PASSIVE_SHARED
                if account.work_mode == WorkMode.PASSIVE_SHARED
                else ScenarioMode.COMMUNITY
                if account.work_mode == WorkMode.NO_WORK
                else ScenarioMode.EXCLUSIVE
            )
            if not is_action_allowed(mode, action_class):
                raise WorkAdmissionError("capability_not_allowed")
            if request_id in account.used_request_ids or request_id in account.planned:
                raise WorkAdmissionError("duplicate_intent")
            account.planned[request_id] = _PlannedAction(
                request_id=request_id,
                action_class=action_class,
                work_fence=work_fence,
                snapshot_epoch=account.snapshot_epoch,
            )

    async def admit_background(self, *, account_id: int, request_id: str, work_fence: int) -> WorkPermit:
        async with self._lock:
            account = self._account(account_id)
            self._assert_current(account, work_fence)
            if account.work_pending:
                self._yield_planned(account)
                raise WorkAdmissionError("work_pending")
            if account.running_origin is not None:
                raise WorkAdmissionError("executor_busy")
            planned = account.planned.get(request_id)
            if planned is None:
                raise WorkAdmissionError("background_not_planned")
            if planned.snapshot_epoch != account.snapshot_epoch:
                raise WorkAdmissionError("stale_background_snapshot")
            account.planned.pop(request_id)
            account.running_origin = "warmup_shared"
            account.running_request_id = request_id
            account.used_request_ids.add(request_id)
            return WorkPermit(account_id, request_id, "warmup_shared", work_fence, planned.snapshot_epoch)

    async def yield_permit(self, permit: WorkPermit) -> None:
        async with self._lock:
            account = self._account(permit.account_id)
            if account.running_request_id != permit.request_id:
                return
            account.running_origin = None
            account.running_request_id = None
            if permit.origin == "work":
                account.work_pending = False
                account.pending_request_id = None
            account.yielded_request_ids.add(permit.request_id)
            account.snapshot_epoch += 1

    async def complete_permit(self, permit: WorkPermit) -> None:
        async with self._lock:
            account = self._account(permit.account_id)
            if account.running_request_id != permit.request_id:
                return
            account.running_origin = None
            account.running_request_id = None
            if permit.origin == "work":
                account.work_pending = False
                account.pending_request_id = None

    async def refresh_background(self, *, account_id: int, work_fence: int) -> int:
        async with self._lock:
            account = self._account(account_id)
            self._assert_current(account, work_fence)
            if account.work_pending or account.running_origin is not None:
                raise WorkAdmissionError("work_active")
            account.snapshot_epoch += 1
            return account.snapshot_epoch

    async def mark_terminal(self, *, account_id: int) -> None:
        async with self._lock:
            account = self._account(account_id)
            account.terminal = True
            self._yield_planned(account)

    async def snapshot(self, *, account_id: int) -> CoordinatorSnapshot:
        async with self._lock:
            account = self._account(account_id)
            return CoordinatorSnapshot(
                work_mode=account.work_mode,
                work_type=account.work_type,
                work_fence=account.work_fence,
                work_pending=account.work_pending,
                running_origin=account.running_origin,
                snapshot_epoch=account.snapshot_epoch,
                planned_count=len(account.planned),
                yielded_request_ids=frozenset(account.yielded_request_ids),
            )

    @staticmethod
    def _assert_current(account: _AccountRuntime, work_fence: int) -> None:
        if account.terminal:
            raise WorkAdmissionError("account_terminal")
        if work_fence != account.work_fence:
            raise WorkAdmissionError("stale_work_fence")
