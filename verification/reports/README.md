# Результаты прогонов

Дата проверки: 2026-11-24/25 UTC. Runner: удалённый `/tmp/ks-warmup-fv-20261125`, Quint 0.34.0, Apalache 0.62.4, Temurin 21 в изолированном каталоге.

## Симуляция — 2 000 трасс × 30 шагов на каждую модель

| Модель | Лог | Результат |
|---|---|---|
| Lifecycle | [lifecycle-invariants.log](lifecycle-invariants.log) | PASS, `inv_all` |
| Shared executor | [executor-invariants.log](executor-invariants.log) | PASS, `inv_all` |
| AI pipeline | [ai-invariants.log](ai-invariants.log) | PASS, `inv_all` |
| Composition | [composition-invariants.log](composition-invariants.log) | PASS, `inv_all` |
| Cohort | [cohort-invariants.log](cohort-invariants.log) | PASS, `inv_all` |

## Bounded verification — Apalache, глубина 8

| Модель | Лог | Результат |
|---|---|---|
| Lifecycle | [lifecycle-verify-bmc8.log](lifecycle-verify-bmc8.log) | PASS, no violation |
| Shared executor | [executor-verify-bmc8.log](executor-verify-bmc8.log) | PASS, no violation |
| AI pipeline | [ai-verify-bmc8.log](ai-verify-bmc8.log) | PASS, no violation |
| Composition | [composition-verify-bmc8.log](composition-verify-bmc8.log) | PASS, no violation |
| Cohort | [cohort-verify-bmc8.log](cohort-verify-bmc8.log) | PASS, no violation |

Отдельные observation runs завершились `[observed]`. Всего **49 ITF witnesses** в [MBT traces](../mbt/traces/README.md), включая readiness rejection, pause, future shared, work UNKNOWN, YIELDED/replan, adversarial AI, racing Handoff, terminal/stale fence и bounded cohort.

## Найденные и исправленные дефекты моделей

- Первый parser conflict `incident_hold` устранён переименованием action.
- Убран неверный запрет terminal после любого прошлого detach; `CLOSED` теперь имеет явную cause.
- UNKNOWN после attach больше не противоречит существующей работе, но блокирует новые намерения.
- Recovery разделён на BASELINE, повторную readiness и отдельный incident detach; abort восстанавливает `stateBeforeAttach` только при валидном decision.
- ORDER pause сохраняется в incident/baseline вместе с WorkAssignment.
- Pending background получает YIELDED; после работы требуется refresh и новый request ID.
- Добавлены immutable work/background request/task IDs и reconcile по совпадающему ID.
- One-shot изменён с WorkAssignment на конкретный post ID; входящие старого поста только evidence.
- Добавлены composition health/fence/CAS и bounded cohort; отклонения не меняют KS GO call count.
- Исправлены predicates наблюдений, чтобы доказывать порядок, а не совпадение глобальных counters.
- Replan больше не стирает завершённые writer evidence.

Сохранённые counterexamples [lifecycle](lifecycle-v2-counterexample.itf.json) и [composition](composition-counterexample.itf.json) оставлены как история исправлений, а не как нормативные трассы.

Результат ограничен моделями и глубиной BMC 8 (12 для witness второго независимого поста). Это не проверка приложения, Telegram или внешней «несвязываемости»; кодовые MBT/contract/property tests выполняются отдельно после реализации.
