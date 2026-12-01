# LOGIC_SPEC ↔ FORMAL_MODEL ↔ CODE — итоговый assessment

Дата: 2026-11-26. Канон: [LOGIC_SPEC](../../docs/superpowers/specs/2026-11-23-account-warmup/LOGIC_SPEC.md). Модели: [Quint](../quint/models). Модельные witnesses: [49 ITF](../mbt/traces/README.md). Runtime MBT: [adapters/replay.py](../mbt/adapters/replay.py).

## 1. Резюме

Реализован полный контур постоянного прогрева в task-owned KS/KS GO worktrees: домен, persistence, Handoff, episode/action lifecycle, scheduler, capability gate, planner/writer, Targets/Knowledge, reactive conversations, readiness для выбора аккаунта, incident-only аккаунты, proxy fail-closed и центральный KS GO OperationGuard. Старый `heat_up` не клонируется и не используется.

Пять Quint-моделей проходят simulation 2 000×30 и Apalache BMC8. Все 49 ITF witnesses проходят и на уровне модели, и через runtime MBT adapters. На момент оценки также пройдены `make verify`, 218 warmup/dispatcher/order tests, KS GO proxy/Guard suites и реальные изолированные MariaDB/Postgres tests.

**Риск:** средний для integration/rollout, низкий для уже покрытых инвариантов домена. Production API, production migrations/deploy и real Telegram activation не выполнялись. Эффективность и внешняя несвязываемость не могут быть доказаны этими тестами.

## 2. Основные операции

| Операция | LOGIC_SPEC | Код | Соответствие | Комментарий / сбой, найденный и исправленный |
|---|---|---|---|---|
| Enroll / discovery | Program непрерывна, behavior не меняется | `application/warmup/programs.py`, `discovery.py`, `database/repository/warmup_program_repository.py` | Да | Идемпотентный Enroll, discovery pagination, `LEGACY_REVIEW` и явный cutoff. `legacy_permission` не создаёт READY |
| Typed readiness | READY только по валидному decision | `domain/warmup/readiness.py`, `application/warmup/readiness.py` | Да | Revisions/health/evidence/UNKNOWN/CloseCause проверяются; premium fallback тоже закрыт |
| Handoff / WorkAssignment | Attach только при валидном decision и drain | `application/warmup/assignments.py`, `programs.py`, `handoff.py`, `OrderAccountAssignmentService` | Да | `state_version` CAS, работа и заказ в одной транзакции. `state_before_attach` сохраняется; `CompleteAttach` требует `DRAINING` |
| Continuous detach | Работа не завершает Program | `domain/warmup/readiness.py`, `WarmupWorkAssignmentService` | Да | `lastWorkType` и behavior сохраняются, detach ведёт в WARMING, не CLOSED |
| Pause / incident | ORDER pause сохраняет WORK_ATTACHED; incident-only аккаунты не теряются | `pause_order`, `WarmupIncidentService`, `HandleAccountIncidentUseCase` | Да | frozen/spamblock → hold, deleted → close cause, повторный frozen идемпотентен |
| EXCLUSIVE / PASSIVE_SHARED | Один owner, работа важнее фона | `AccountWorkCoordinator`, `OrderRunner`, `WarmupSupervisor` | Да | Проверены race 20 admissions, work pending/running, stale fence, YIELDED/refresh/new intent |
| UNKNOWN / request identity | Нет blind retry, reconcile по доказательству | `domain/warmup/actions.py`, `application/warmup/reconcile.py`, `WarmupKsGoClient`, `WarmupSupervisor` | Да | request_id/task_id совпадение обязательно; restart reconcile не создаёт новый intent |
| Planner / writer | Отдельные роли, writer только текст | `ks_core/warmup/models.py`, `ModelAssignment`, `OpenAIPlanner/Writer` | Да | Разные base URLs/keys/models/timeouts/prompt/schema/fallback. Planner `auto` через whitelist, writer tools отсутствуют |
| Per-post one-shot | Одиночный comment на пост, новый пост разрешён | `domain/warmup/shared_posts.py`, `WarmupConversationRepository`, `WarmupSupervisor` | Да | `ONE_SHOT_COMPLETE` по post ID; входящие — evidence, не новый ход |
| Targets / Knowledge / Observations | Контекст и проверенные факты вместо выдумок | `WarmupTargetRepository`, `WarmupKnowledgeRepository`, `WarmupTargetObservationRepository`, Supervisor preconditions | Да | C04 требует APPROVED KnowledgeItem; missing knowledge → NOOP; read_updates сохраняет TargetObservation |
| Reactive subscriptions | Дедуп и корректный thread state | `WarmupSubscriptionService`, `WarmupInboundService`, `ApplyWarmupIncomingMessageUseCase` | Да | Пустые keywords, `(account,peer,message)` dedup, shared/order только evidence |
| Proxy boundary | Прокси только KS GO, fail closed | `worker/gotd/client/proxy.go`, `client.go` | Да | Broken SOCKS5/context dialer → error, нет direct fallback; credentials в warmup не передаются |
| KS GO operation ledger | Все источники через один Guard | `control-plane/.../operation_guard.go`, Ent `operations.go`, TaskService.Create | Да | Replay до Guard, ledger включает все исходы, opt-in per-class policy без дефолтных магических лимитов |
| A/B effectiveness | Control/Passive/Community/Shared cohorts | `WarmupExperimentPolicy`, `WarmupExperimentRepository`, `PlanWarmupEpisodeUseCase` | Да | Arm сохраняется, детерминирован по behavior_id, не account_id; CONTROL/Passive блокируют public действие |
| Restart / NOOP | Running recovery, истёкшие без catch-up, writer abstain | `WarmupEpisodeRepository`, `MarkWarmupEpisodeNoopUseCase`, Supervisor | Да | `expire_stale` → `recover_running` → `list_due`; abstain = NOOP, transport error = UNKNOWN |

## 3. Формальные свойства и код

| Свойство FORMAL_MODEL | Проверка кода | Комментарий |
|---|---|---|
| READY требует валидную decision | Да | `WarmupReadinessDomainService._blockers` + stale attach trace |
| Attach не кладет CLOSED | Да | detach/recovery/closeCause разделены |
| Один submit на intent | Да | `ActionIntentDomainService.submit`, DB unique request IDs, KS GO admission |
| UNKNOWN не стирается таймаутом | Да | `ApplyWarmupActionOutcomeUseCase`, `ReconcileWarmupUnknownActionUseCase`, restart loop |
| Работа не одновременна с фоном | Да | `AccountWorkCoordinator`, OrderRunner reservation permit, ApplyTickResult release |
| Старый background не переносится через работу | Да | `yield_permit`, `refresh_background`, новый request ID |
| Planner без writer не отправляет текст | Да | `OpenAIWriter`, `ModelAssignment` role validation, `WritingRequest` only |
| One-shot только на пост | Да | `SharedPostPolicy` + ConversationThread unique tuple |
| Rejection не создаёт KS GO calls | Да | Admission до `create_task`, negative tests, `WorkAdmissionError` до adapter call |
| 100 distinct behavior vectors | Да | `BehaviorInstanceGenerator.generate_cohort(100)` и `normalized_vector()` property test |
| Естественные совпадения окон допустимы | Да | `reach_natural_window_collision` + cohort runtime adapter |
| Proxy credentials не покидают KS GO | Да | `WarmupKsGoClient` использует только account_id/request_id/metadata, не proxy config |

## 4. «Зелёная верификация, красный код» — найденные и исправленные разрывы

- **Готовность без Program:** auto acquisition premium fallback обходил readiness. Исправлен фильтр и fallback; тест блокирует обход.
- **Attach без Handoff:** `OrderAccountAssignmentService` раньше мог назначить аккаунт без WarmupProgram. Теперь attach и назначение заказа в одной транзакции.
- **Writer abstain:** вместо NOOP возникал FAILED. Добавлен `MarkWarmupEpisodeNoopUseCase` и отдельный catch.
- **Transport UNKNOWN:** потерянный HTTP outcome больше не классифицируется как FAILED автоматически.
- **Restart:** running Episodes и истёкшие окна не восстанавливались корректно. Добавлены `recover_running` и `expire_stale` перед due query.
- **Deferred enrollment:** fallback обходил discovery/readiness. Теперь ensure/readiness вызывается и в deferred path.
- **One-shot:** глобальный WorkAssignment-level запрет заменён на per-post state и ConversationThread evidence.
- **Input identity:** HTTP CreateTask не принимал metadata; добавлено поле в KS GO handler, request_id сохраняется и сериализуется через отдельный adapter.
- **Proxy:** сломанный proxy раньше возвращал nil/direct. Теперь ошибка и client не создаётся.
- **Experiment identity:** insert assignment не возвращал PK. Исправлен `created.id` и подтверждено настоящей MariaDB.

## 5. Оставшиеся ограничения / rollout blockers

1. **Production API/deploy:** ветки не развёрнуты. Production migration 114 не запускалась на production; проверка выполнялась только на изолированной MariaDB.
2. **Real Telegram:** не выполнялись реальные аккаунты, поэтому нет внешнего доказательства чтения/комментариев/ограничений, доставки или Telegram semantics сверх generated schemas.
3. **Эффективность:** A/B assignment и persistence есть, но ещё нужен отдельный анализ `incident`, ручных ответов и Telethon disconnect с confidence intervals. Он не должен выдаваться за уже доказанный результат.
4. **Legacy rollout:** `LEGACY_REVIEW` и permission есть, но для перехода нужен явный `WARMUP_ENFORCE_ENROLLMENT_AT` и migration runbook. По умолчанию readiness shadow, shared disabled.
5. **Metrics:** доменные и operational tests есть; полноценный cohort/health/correctness metric pipeline и отчёты по периодам не реализованы как отдельный production dashboard.
6. **Test baseline:** весь проект `make verify` проходит; старые Pyright warnings вне task-owned warmup модулей остаются предсуществующими. Полный `make test` не использовался как release gate из-за известного baseline и внешних зависимостей; запускались релевантные regression suites.
7. **No unlinkability claim:** поведенческая независимость, отсутствие общих clocks/templates и 100 разных vectors доказаны только как внутренние свойства. Telegram или сторонний наблюдатель всё равно может связать аккаунты.

## 6. Итоговая оценка

Для task-owned кода соответствие логике **высокое**: нормативные модели и реальные Domain Services согласованы, P0/P1 из независимого ревью закрыты, критические production-риски из кода исправлены и покрыты тестами. Для production rollout статус — **conditional**: требуется изолированный staging, shadow → enforce, затем Passive → Community → Shared experimental с kill switches, отдельная миграция и ограниченный пилот. Production-ready не объявляется до этих шагов и анализа пилота.
