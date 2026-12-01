# Независимое ревью моделей — требуемые исправления

Дата: 2026-11-25. Ревью выполнено одним разрешённым субагентом read-only, без новых запусков и изменений.

## Критический вывод

Прежние PASS являются proofs трёх ограниченных абстракций, а не safety-kernel sign-off. До реализации нужно закрыть следующие дефекты модели/MBT.

| ID | Finding | Обязательное разрешение |
|---|---|---|
| P0-readiness | READY/attach зависели фактически только от `!unknownOpen` | Typed readiness, health/identity/ownership/evidence/revisions/validity на ready/reserve/commit и negative traces |
| P1-recovery | Recovery молча ставил READY и снимал работу | Настоящий BASELINE, отдельные recovery/readiness/detach |
| P1-composition | Нет fence/CAS/racing owners и composition health↔executor↔AI | Общая composition-модель, конкурирующие Handoff, terminal/stale actions, ноль побочных эффектов при отказе |
| P1-yield | Pending background переживал работу со старым Snapshot | YIELDED/CANCELLED и replan по новому Snapshot/fence |
| P1-adversarial | Whitelist проверялся без недобросовестных requests | Отдельные negative transitions для chat/DM/dialog, mutation tools/planner text/writer targets |
| P1-identity | UNKNOWN был только enum counter для background, work и request IDs отсутствовали | Immutable intent/request/task identity, work UNKNOWN, поиск evidence по тому же ID |
| P1-one-shot | Shared comment блокировал новые посты до detach | Per-post thread identity/epoch; новый пост возможен, старый ответ только evidence |
| P1-acceptance | Не хватало pause/restart/SSE/cohort/proxy evidence | Дополнить модели и обязательные code/property/contract tests до sign-off |
| P2-close | `closed` исключал admin close, shared future был запрещён навсегда | `closeCause`; future shared только после явного capability declaration |
| P2-observations | Часть predicates опиралась на глобальные counters/текущие профили | Per-episode history и точные request/outcome/sent-profile snapshots |
| P2-docs | 12 vs 15 witnesses; AI ITF доказывал Program без Program; abort ALWAYS READY | Исправить docs; abort в `stateBeforeAttach` |

## Правила интерпретации

BMC8 и симуляция не являются unbounded proof или тестом приложения. `reconcile` — абстракция внешнего доказательства; реальный KS GO by-request проверяется контрактом. Telegram semantics, качество текста, числовые лимиты и внешняя несвязываемость не доказываются Quint. Proxy остаётся отдельным KS GO fail-closed test.

Повторный sign-off возможен только после повторных моделей, точных witnesses и отражения ограничений в reports. Затем начинаются implementation plan и TDD.

## Разрешение после переработки

| Finding | Статус | Доказательство |
|---|---|---|
| P0 readiness | MODEL_CLOSED | Typed `Decision` + revisions/health/evidence в lifecycle; [stale rejection](../mbt/traces/lifecycle-bmc-reach_attach_rejected_stale.itf.json) |
| P1 recovery | MODEL_CLOSED | BASELINE + no decision + сохранённая работа; [recovery trace](../mbt/traces/lifecycle-bmc-reach_recovery_baseline.itf.json) |
| P1 composition | MODEL_CLOSED | Добавлены health/fence/CAS/racing work; [composition](../quint/models/warmup_safety_composition.qnt) и 12 witnesses |
| P1 YIELDED | MODEL_CLOSED | Работа отменяет pending фон, refresh создаёт новый intent; [yield](../mbt/traces/executor-bmc-reach_yield.itf.json), [replan](../mbt/traces/executor-bmc-reach_replan_new_intent.itf.json) |
| P1 adversarial | MODEL_CLOSED | Отдельные chat/DM/dialog, mutation tool, planner text, writer target traces; executed calls не растут |
| P1 identity | MODEL_CLOSED | Immutable work/background request/task IDs, work UNKNOWN, reconcile по ID; [work reconcile](../mbt/traces/executor-bmc-reach_work_reconciled.itf.json) |
| P1 one-shot | MODEL_CLOSED | Per-post IDs, новый пост разрешён, старый только evidence; [new post](../mbt/traces/ai-bmc-reach_new_post_after_one_shot.itf.json), [incoming](../mbt/traces/ai-bmc-reach_incoming_evidence.itf.json) |
| P1 restart/SSE/cohort/proxy | CODE_PENDING | В обязательном MBT/code/property/contract наборе; не объявляется доказанным до реализации |
| P2 close/future | MODEL_CLOSED | `closeCause`; future shared только после явной capability; [future shared](../mbt/traces/lifecycle-bmc-reach_future_shared.itf.json) |
| P2 observations/docs | MODEL_CLOSED | History/event/request/post snapshots; 49 актуальных ITF; abort только в валидный `stateBeforeAttach` |

**Формальный sign-off ограничен моделями и глубиной BMC:** все 5 моделей проходят simulation 2 000×30 и Apalache BMC8; 49 witnesses получены повторно. Это не production-code sign-off. Переход к реализации разрешён только с сохранением обязательных CODE_PENDING проверок.
