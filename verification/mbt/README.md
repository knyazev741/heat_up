# Model-Based Testing

Источник: [49 ITF witnesses](traces/README.md). Модели: [Quint](../quint/models). Логика: [LOGIC_SPEC](../../docs/superpowers/specs/2026-11-23-account-warmup/LOGIC_SPEC.md). Независимое ревью: [LOGIC_REVIEW](../reports/LOGIC_REVIEW.md).

## Протокол переноса в приложение

1. Для каждой модели создаётся adapter, который вызывает реальные Use Cases/executor boundaries, а не внутренние setters состояния.
2. Начальные данные создаются через обычные enroll/work/model-assignment fixtures.
3. Каждый переход сверяет API result, persisted state, outbox и список KS GO calls.
4. Для отклонённого перехода дополнительно проверяются неизменность прежнего состояния и отсутствие нового Task/message/join/reaction/direct dial.
5. Сначала трасса должна упасть на отсутствующей реализации по ожидаемой причине, затем пройти после реализации. Упрощение трассы под код запрещено.

## Обязательные тестовые наборы

- **Lifecycle:** typed readiness, stale revision/health/owner rejection, ORDER attach/detach/pause, future exclusive/shared, recovery BASELINE, admin/terminal close, сохранение behavior instance.
- **Executor:** shared whitelist, work preemption, один submit на intent, work/background UNKNOWN, reject/reconcile/detach, YIELDED→refresh→новый request ID.
- **AI:** одинаковый и разный model ID, независимые конфигурации, writer abstain, stale context, per-post one-shot, новый пост, входящие в sent/idle, adversarial tools/targets.
- **Composition:** два racing Handoff, terminal до/после submit, stale Action после fence, повторный CAS, `previousKsGoCalls == ksGoCalls` при отказе.
- **Restart/events:** восстановление valid Episodes, закрытие истёкших без catch-up, duplicate SSE/reconnect не создаёт второй reply или второй Task.
- **Cohort:** генерация 100 аккаунтов даёт 100 различных сохранённых behavior vectors; нет seed=`account_id`, общего clock/текста/сценария; каждый replan меняет только свой account. Статистический анализ не выдаётся за доказательство внешней несвязываемости.
- **KS GO proxy:** включённый прокси + broken dialer = client error и ноль direct dials; отдельный unit/contract test без реального Telegram.

## Воспроизведение моделей

```bash
quint run verification/quint/models/warmup_program_lifecycle.qnt --invariant inv_all --max-samples 2000 --max-steps 30
quint run verification/quint/models/warmup_shared_executor.qnt --invariant inv_all --max-samples 2000 --max-steps 30
quint run verification/quint/models/warmup_ai_pipeline.qnt --invariant inv_all --max-samples 2000 --max-steps 30
quint run verification/quint/models/warmup_safety_composition.qnt --invariant inv_all --max-samples 2000 --max-steps 30
quint run verification/quint/models/warmup_cohort.qnt --invariant inv_all --max-samples 2000 --max-steps 30

quint verify verification/quint/models/warmup_program_lifecycle.qnt --invariant inv_all --max-steps 8
quint verify verification/quint/models/warmup_shared_executor.qnt --invariant inv_all --max-steps 8
quint verify verification/quint/models/warmup_ai_pipeline.qnt --invariant inv_all --max-steps 8
quint verify verification/quint/models/warmup_safety_composition.qnt --invariant inv_all --max-steps 8
quint verify verification/quint/models/warmup_cohort.qnt --invariant inv_all --max-steps 8
```

По правилам владельца эти команды выполняются на удалённом изолированном стенде. Локальные результаты без повторного прогона не считаются новой проверкой после изменений.
