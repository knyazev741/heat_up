# Проверенные ITF-трассы — 49 witnesses

Каждый файл получен через `quint verify --observation ...` после независимого ревью и исправления моделей. Это bounded witnesses моделей, а не результат выполнения приложения. Порядок событий подтверждён состояниями/history variables, а не названием файла.

## 1. Lifecycle — 8 трасс

Модель: [warmup_program_lifecycle.qnt](../../quint/models/warmup_program_lifecycle.qnt).

| ITF | Что доказано |
|---|---|
| [shared order](lifecycle-bmc-shared.itf.json) | Typed readiness → attach `ORDER/passive_shared` → attached; Program не закрыта |
| [future exclusive](lifecycle-bmc-reach_future_exclusive.itf.json) | Другой `work_type` работает через тот же readiness/attach контур |
| [future shared](lifecycle-bmc-reach_future_shared.itf.json) | Shared future работа возможна только при явно разрешённой capability |
| [ORDER detach](lifecycle-bmc-reach_order_detach.itf.json) | `ORDER → detach → WARMING`, `lastWorkType=order`, behavior сохранён, нет `CLOSED` |
| [pause shared](lifecycle-bmc-reach_pause_shared.itf.json) | ORDER pause сохраняет `WORK_ATTACHED` и `passive_shared` |
| [pause exclusive](lifecycle-bmc-reach_pause_exclusive.itf.json) | ORDER pause сохраняет `WORK_ATTACHED` и `exclusive` |
| [stale readiness rejected](lifecycle-bmc-reach_attach_rejected_stale.itf.json) | Несовпадение program revision блокирует attach без изменения работы |
| [incident recovery baseline](lifecycle-bmc-reach_recovery_baseline.itf.json) | Recovery входит в BASELINE с `no_decision` и сохранённой работой, без автоматического READY/detach |

## 2. Shared executor — 14 трасс

Модель: [warmup_shared_executor.qnt](../../quint/models/warmup_shared_executor.qnt).

| ITF | Что доказано |
|---|---|
| [shared comment](executor-bmc-reach_shared_comment.itf.json) | Shared comment получает один background executor и один submit |
| [work waiting](executor-bmc-reach_work_waiting_during_background.itf.json) | Работа может появиться во время уже running background и ждать его завершения |
| [work after background](executor-bmc-reach_work_after_background.itf.json) | Точная последовательность `background complete → enqueue work → submit work` |
| [background UNKNOWN](executor-bmc-reach_unknown.itf.json) | Потерянный outcome оставляет один request/task ID и не создаёт новый pending intent |
| [UNKNOWN retry rejected](executor-bmc-reach_unknown_retry_rejected.itf.json) | Новый intent при UNKNOWN отклонён по тому же request ID, второго submit нет |
| [reconcile success](executor-bmc-reach_reconciled.itf.json) | Только evidence по совпадающему request ID переводит UNKNOWN в `reconciled_success` |
| [reconcile then detach](executor-bmc-reach_detach.itf.json) | Точная последовательность `reconcile → detach`, UNKNOWN не стёрт таймаутом |
| [work UNKNOWN](executor-bmc-reach_work_unknown.itf.json) | Работа тоже имеет UNKNOWN с одним work request/task ID |
| [work reconcile](executor-bmc-reach_work_reconciled.itf.json) | Work outcome разрешается только evidence по совпадающему work request ID |
| [YIELDED](executor-bmc-reach_yield.itf.json) | Появление работы отменяет не начатый фон, сбрасывает Snapshot, submitCount=0 |
| [replan new intent](executor-bmc-reach_replan_new_intent.itf.json) | После YIELDED/refresh создаётся новый request ID, старый intent не переносится |
| [free chat rejected](executor-bmc-reach_forbidden_free_chat.itf.json) | Свободный чат в shared отклонён без изменения активной операции |
| [private rejected](executor-bmc-reach_forbidden_private.itf.json) | ЛС-текст в shared отклонён без изменения активной операции |
| [dialog turn rejected](executor-bmc-reach_forbidden_dialog.itf.json) | Продолжение диалога в shared отклонено без изменения активной операции |

## 3. AI pipeline — 12 трасс

Модель: [warmup_ai_pipeline.qnt](../../quint/models/warmup_ai_pipeline.qnt).

| ITF | Что доказано |
|---|---|
| [same model, distinct roles](ai-bmc-reach_same_model_distinct_roles.itf.json) | Одинаковый model ID допустим; planner/writer evidence на момент send раздельны |
| [shared comment](ai-bmc-reach_shared_comment.itf.json) | Post ID добавлен в one-shot set; writer evidence присутствует |
| [new independent post](ai-bmc-reach_new_post_after_one_shot.itf.json) | После one-shot можно комментировать новый пост, не дожидаясь detach |
| [writer abstain](ai-bmc-reach_writer_abstain.itf.json) | `NOOP`, текущий request не отправлен, planner text не подменяет writer |
| [stale context](ai-bmc-reach_stale_context.itf.json) | Контекст инвалидирован, текущий request не отправлен |
| [detach](ai-bmc-reach_detach.itf.json) | Новый thread epoch, shared restrictions сняты только после detach |
| [comment then detach](ai-bmc-reach_detach_after_comment.itf.json) | `lastDetachSentCount` доказывает порядок именно comment → detach |
| [mutation tool rejected](ai-bmc-reach_mutation_tool_rejected.itf.json) | Попытка mutation tool зафиксирована, executed mutation calls = 0 |
| [planner text rejected](ai-bmc-reach_planner_text_rejected.itf.json) | Planner без writer не отправляет текст |
| [writer target rejected](ai-bmc-reach_writer_target_rejected.itf.json) | Writer не выбирает target и не меняет план |
| [duplicate shared post rejected](ai-bmc-reach_duplicate_shared_rejected.itf.json) | Повторный comment на тот же post ID не создаёт новую отправку |
| [incoming evidence](ai-bmc-reach_incoming_evidence.itf.json) | Входящий ответ сохраняется в `sent` или `idle` без нового хода |

## 4. Composition — 12 трасс

Модель: [warmup_safety_composition.qnt](../../quint/models/warmup_safety_composition.qnt).

| ITF | Что доказано |
|---|---|
| [racing Handoff rejected](composition-bmc-reach_race_rejected.itf.json) | Второй Handoff отклонён, активной работы и KS GO calls нет |
| [only one Handoff commit](composition-bmc-reach_race_one_commit.itf.json) | После отказа конкурента только один WorkAssignment становится активным |
| [stale fence rejected](composition-bmc-reach_stale_rejected.itf.json) | Draft старого fence отклонён, число KS GO calls не изменилось |
| [terminal submission rejected](composition-bmc-reach_terminal_rejected.itf.json) | Terminal health блокирует новую отправку без изменения call count |
| [work priority rejected](composition-bmc-reach_work_priority_rejected.itf.json) | Фон не получает submit при pending работе |
| [writer submitted](composition-bmc-reach_writer_sent.itf.json) | Только writer-ready evidence допускает writer submission |
| [background submitted](composition-bmc-reach_background_submitted.itf.json) | Background submit возможен при текущем fence и свободном executor |
| [detach then replan](composition-bmc-reach_detach_replan.itf.json) | Replan получает новый fence, завершённые evidence сохраняются |
| [planner text rejected](composition-bmc-reach_planner_rejected.itf.json) | Planner text без writer evidence не вызывает KS GO calls |
| [terminal after submission](composition-bmc-reach_terminal_after_submission.itf.json) | Terminal после in-flight не создаёт ложного нового действия и не доказывает исход старого |
| [work after background](composition-bmc-reach_work_after_background.itf.json) | Работа запускается после завершения фона, не одновременно с ним |
| [detach after commit](composition-bmc-reach_detach_after_commit.itf.json) | После commit работа может быть отвязана без завершения поведения |

## 5. Cohort — 3 трассы

Модель: [warmup_cohort.qnt](../../quint/models/warmup_cohort.qnt).

| ITF | Что доказано |
|---|---|
| [three unique behaviors](cohort-bmc-reach_three_unique.itf.json) | Bounded трёхаккаунтная cohort получает разные behavior IDs |
| [independent plans](cohort-bmc-reach_independent_plans.itf.json) | Каждый аккаунт независимо меняет план, чужие behavior/schedule не перезаписываются |
| [natural window collision](cohort-bmc-reach_natural_window_collision.itf.json) | Естественное совпадение окон допустимо и не принудительно «исправляется» вредным действием |

## Правила переноса в приложение

Для каждой трассы adapter вызывает обычные Use Cases/executor boundaries. Сверяются ответ, persisted state, outbox и KS GO calls. Для отказа обязательны неизменность прежнего Action/work fence и отсутствие нового Task/message/join/reaction/direct dial. Нельзя заменить bounded witness простым проведением счастливого сценария вручную или ослабить ожидание без изменения LOGIC_SPEC и повторной верификации.
