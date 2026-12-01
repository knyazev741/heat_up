# Account Warmup — формальная верификация

Каноническая логика: [LOGIC_SPEC v1.1](../docs/superpowers/specs/2026-11-23-account-warmup/LOGIC_SPEC.md). Индекс: [LOGIC.md](../LOGIC.md).

## Модели после независимого ревью

| Модель | Область | Критичные свойства |
|---|---|---|
| [warmup_program_lifecycle.qnt](quint/models/warmup_program_lifecycle.qnt) | Непрерывная Program, typed readiness, WorkAssignment, attach/detach/pause/recovery | READY только при валидном decision, работа не меняет behavior, shared future только с capability, `CLOSED` имеет terminal/deleted/admin cause |
| [warmup_shared_executor.qnt](quint/models/warmup_shared_executor.qnt) | Work/background intents, request/task IDs, priority, YIELDED, UNKNOWN/reconcile | Один submit на intent, совпадение ID, работа вытесняет старый фон, replay только после refresh, запрещённые chat/DM/dialog |
| [warmup_ai_pipeline.qnt](quint/models/warmup_ai_pipeline.qnt) | Planner/writer, stale context, per-post one-shot, adversarial AI | Writer evidence обязательно, нет mutation tools/target selection, новый пост возможен, старый пост не продолжается |
| [warmup_safety_composition.qnt](quint/models/warmup_safety_composition.qnt) | Health + fence + racing Handoff + executor + writer | Один work owner, submit только при fresh health/fence, нет одновременного исполнения, rejection не создаёт KS GO calls |
| [warmup_cohort.qnt](quint/models/warmup_cohort.qnt) | Bounded трёхаккаунтная cohort | Уникальные behavior IDs, независимые replan transitions, естественные совпадения окон допустимы |

## Фактически выполненные проверки

Проверки выполнялись на удалённом изолированном каталоге `/tmp/ks-warmup-fv-20261125`, без Docker, production БД/API и Telegram-аккаунтов. Локальный ноутбук как test runner не использовался.

1. `quint run <model> --invariant inv_all --max-samples 2000 --max-steps 30` — для каждой из пяти моделей, все `PASS`.
2. `quint verify <model> --invariant inv_all --max-steps 8` — Apalache 0.62.4, все `PASS`.
3. `quint verify <model> --observation <reach...>` — 49 разрешённых/запрещённых сценариев достигнуты, ITF сохранены в [каталоге трасс](mbt/traces/README.md).

Логи: [verification/reports](reports/README.md). Команды для воспроизведения и границы результата — [mbt/README.md](mbt/README.md).

## Независимое ревью и исправления

Первоначальный комплект был остановлен ревью: READY без readiness, recovery с автоматическим READY/detach, отсутствие fence/CAS/composition, pending background через работу, декоративные whitelist/tool checks, UNKNOWN без request IDs, one-shot на весь WorkAssignment, слабые observation predicates и документационные несогласованности.

Все P0/P1/P2 разобраны в [LOGIC_REVIEW.md](reports/LOGIC_REVIEW.md). Модели переписаны, composition/cohort добавлены, observations усилены `stateBeforeAttach`, `lastWorkType`, `previousEvent`, per-request IDs, per-post IDs и `lastDetachSentCount`. Все перечисленные проверки повторены после исправлений.

## Границы доказательства

Apalache доказывает инварианты только внутри выбранной модели и до 8 переходов; это не unbounded proof. 2 000 случайных трасс длиной 30 — дополнительная симуляция, не заменяет bounded verification. Witness для нового независимого поста получен на глубине 12, потому что сценарий требует двух циклов.

Модель не доказывает качество человеческого текста, реальную семантику Telegram, внешнюю «несвязываемость» аккаунтов, distributed lock реальной БД или безопасность числовых лимитов. `reconcile` — абстракция внешнего доказательства; реальный KS GO by-request проверяется контрактом. Proxy fail-closed проверяется отдельным Go unit/contract test. C21 дополнительно требует property test генерации 100 аккаунтов и cohort-анализа, одной bounded модели трёх аккаунтов недостаточно для production sign-off.

Перед изменением кода сначала обновляются LOGIC_SPEC и соответствующая модель, затем повторяются обе проверки и MBT-трассы. При контрпримере различаются ошибка правила, модели, трассы и реализации.
