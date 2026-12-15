# Full Warmup Logic — production runbook

## Статус

HitUp `main` содержит полный контур утверждённой логики в `warmup_runtime.py`, `warmup_sqlite.py` и approved domain modules. Production image — `heat_up:49cfdc3` с новой современной domain-only админкой, OpenAI-compatible fallback и `WARMUP_ONLY_ENROLL` guard.

Это реализация логики, а не доказательство эффективности или внешней несвязываемости аккаунтов.

## Что реализовано

| Контур | Реализация |
|---|---|
| Program | Непрерывная `WarmupProgram`; enrollment не повторяется |
| WorkAssignment | `EXCLUSIVE` по умолчанию, explicit `PASSIVE_SHARED`, continuous detach |
| Readiness | Typed decisions, TTL, health/evidence/manual-hold/UNKNOWN/close blockers |
| Handoff | `Begin → Drain → Complete`, CAS, cancel reserved, submitted/UNKNOWN block |
| Episode | Single active Episode per account, leases, expiry, restart recovery |
| Action | request IDs, semantic dedup, RESERVED→SUBMITTED→SUCCEEDED/FAILED/UNKNOWN, outcome CAS |
| Recovery | Matching request/task identity; operator evidence for direct transport; no blind retry |
| Behavior | Independent secret BehaviorInstance, persistent plans, NOOP and writer abstention |
| Targets | Legacy membership backfill, subscriptions with durable dedup, observations |
| Threads | Reply/mention detection, roots, turn/TTL caps, incoming/outgoing transitions |
| COMMUNITY | Join/leave, read, reactions, public comments, poll vote, whitelisted bot button |
| PASSIVE_SHARED | Read/reaction/one-shot comment/whitelisted bot button only; work lane has priority |
| Planner/writer | Independent persisted profiles, read-only planner tools, writer has no tools |
| Experiments | Control/Passive/Community/Shared arms, aggregate cohort evidence |
| Operations | API attach, cohort report, safety switch, backups and rollback |

## Toggles

Production pilot:

```env
SCHEDULER_ENABLED=false
WARMUP_FULL_LOGIC_ENABLED=true
WARMUP_PASSIVE_ENABLED=true
WARMUP_COMMUNITY_ENABLED=true
WARMUP_PILOT_ACCOUNT_IDS=212,216
WARMUP_PRIVATE_CONVERSATIONS_ENABLED=false
WARMUP_GROUP_CHATS_ENABLED=false
WARMUP_REAL_CHAT_PARTICIPATION_ENABLED=false
WARMUP_PASSIVE_SHARED_ENABLED=false
WARMUP_READINESS_ENFORCE=false
WARMUP_ORDER_COEXISTENCE=exclusive
```

`SCHEDULER_ENABLED=false` означает ручной запуск. Для автоматического цикла его можно включить только после проверки стабильности.

## Фактические проверки

- **165/165 offline tests** в полном наборе, включая domain dashboard, fallback и warmup-only enrollment.
- **49/49 MBT traces** через реальные domain services.
- Production read cycle: `evaluate_target → completed`, Action `succeeded`; настоящие `message_id` и KS GO `task_uuid` сохраняются.
- Production reaction: аккаунт 743 / `@Anna_akinina`, пост 3403, `outcome=succeeded`, task UUID сохранён.
- 15 аккаунтов перенесены на отдельного warmup-only владельца; активных broadcast jobs — 0, прежний клиент не видит их для назначения.
- Дубликаты активных каналов между аккаунтами устранены миграцией; `DUPLICATE_ACTIVE=0`, schema version 2.
- Production writer: `stale_context_after_writer` при появлении нового поста во время генерации. Это корректный NOOP, а не отправка устаревшего контекста.
- Live discovery через self-hosted SearXNG: тематические Python/Telegram каналы с реальными usernames и score; Google quota не требуется.
- Dashboard: per-account метрики чтения, joins и NOOP за 24 часа; мобильный layout на 390px проверен.
- Dashboard login, все разделы и мобильный layout на 390px проверены через Playwright; overflow отсутствует. Новая версия включает sidebar, execution pulse, hero metrics и mobile drawer.
- Active Episode uniqueness, Handoff drain, one-shot comment, UNKNOWN recovery и CAS проверены на реальном SQLite.

## Dashboard

Новая админка только для текущей логики:

```text
https://heatup.knyazservice.com/dashboard/
```

Разделы: Overview, Accounts, Targets, Episodes, Work, Cohort, Search, Settings. Legacy NiceGUI routes не используются.

До публичного доступа задайте `DASHBOARD_PASSWORD_HASH` и `DASHBOARD_SECRET`: при пустом hash действует пароль `admin`.

DeepSeek official primary; fallback задаётся отдельно:

```env
WARMUP_FALLBACK_API_BASE_URL=https://fallback.example.com
WARMUP_FALLBACK_API_KEY=replace_me
WARMUP_FALLBACK_MODEL=deepseek-chat
```

Безопасная установка DeepSeek key на хосте:

```bash
read -s -p 'DeepSeek API key: ' DS_KEY
python3 /root/heat_up/scripts/set_deepseek_key.py "$DS_KEY"
unset DS_KEY
```

После смены `.env` пересоздайте контейнер с теми же volumes и rollout flags, а не только `docker restart`.

## API keys и warmup-only импорт

`DEEPSEEK_API_KEY` — официальный DeepSeek primary. Для fallback дополнительно задайте `WARMUP_FALLBACK_API_BASE_URL`, `WARMUP_FALLBACK_API_KEY` и при необходимости `WARMUP_FALLBACK_MODEL`. Fallback необязателен.

При импорте аккаунтов из KS GO оставляйте `reserved_for = null` и `status = 0` в Admin. Не назначайте аккаунт в заказ. Для строгого режима включите:

```env
WARMUP_ONLY_ENROLL=true
```

Тогда reserved или работающие сессии отклоняются при enroll и warmup cycle. При `false` сохраняется обычное поведение: `EXCLUSIVE` не смешивает работу и прогрев, но само назначение в заказ не блокируется внешним Admin.

## Ручной запуск

Через `WarmupScheduler.warmup_account(account_id)` или HTTP `POST /accounts/{id}/warmup-now` с Bearer token.

Прямой planned cycle:

```python
from datetime import UTC, datetime, timedelta
from scheduler import WarmupScheduler

scheduler = WarmupScheduler()
await scheduler.warmup_account(212)
await scheduler.full_runtime.run_due(
    account_id=212,
    now=datetime.now(UTC) + timedelta(minutes=1),
)
```

`BehaviorPlan` сохраняется. Если окно ещё не наступило, действий не будет. Если planned_end истёк, Episode получает `EXPIRED`, а не выполняется поздно.

## Ключи и модели

Секреты только в `/root/heat_up/.env` или secret manager:

- `DEEPSEEK_API_KEY` — planner/writer.
- `TELEGRAM_API_BASE_URL`, `TELEGRAM_API_KEY` — Telegram session RPC.
- `ADMIN_API_BASE_URL` — health/status lookup.
- `WARMUP_PLANNER_MODEL`, `WARMUP_WRITER_MODEL` — независимые defaults; assignments сохраняются по `(account_id, role)`.

API token для HTTP endpoints создаётся отдельно:

```bash
docker exec heat_up_service python manage_tokens.py create \
  --name "full-warmup-operator" \
  --description "Full warmup pilot"
```

## Observation

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/scheduler/status
curl http://127.0.0.1:8080/accounts/212 -H "Authorization: Bearer $PILOT_API_TOKEN"
curl http://127.0.0.1:8080/accounts/216 -H "Authorization: Bearer $PILOT_API_TOKEN"
curl http://127.0.0.1:8080/warmup/cohort/report -H "Authorization: Bearer $PILOT_API_TOKEN"
docker logs --tail 200 heat_up_service
```

Смотреть:

- `warmup_episode_records`: `scheduled/completed/noop/expired`;
- `warmup_action_records`: `reserved/submitted/succeeded/failed/unknown`;
- `warmup_handoffs`: `attaching/draining/completed`;
- `warmup_conversations`: incoming/outgoing and `ONE_SHOT_COMPLETE`;
- `warmup_outbox`: outcome events;
- `warmup_coordinator_state`: work fences and pending work.

## Work attach перед первым work action

```bash
curl -X POST http://127.0.0.1:8080/warmup/work/attach \
  -H "Authorization: Bearer $PILOT_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"account_id": 212, "work_id": 1001, "work_mode": "exclusive"}'
```

`PASSIVE_SHARED` требует отдельного `WARMUP_PASSIVE_SHARED_ENABLED=true` и `WARMUP_ORDER_COEXISTENCE=passive_shared`. Не включать их без фактической order integration и наблюдения приоритета.

## UNKNOWN recovery

`SUBMITTED` без результата не повторяется. `UNKNOWN` блокирует readiness/handoff. Reconcile разрешён только по совпадающему request ID и подтверждённому evidence; при наличии task UUID он тоже обязан совпасть. После reconcile оставшиеся UNKNOWN пересчитываются, поэтому один завершённый Action не скрывает другие открытые UNKNOWN.

## Stop/rollback

```bash
curl -X POST http://127.0.0.1:8080/warmup-actions/switch \
  -H "Authorization: Bearer $PILOT_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"paused": true, "reason": "stop full warmup pilot"}'
```

Или `docker stop heat_up_service`.

Backup: `/root/backups/heat_up/pre-3c2eb7c`. Предыдущий stopped container сохраняется для rollback. Не включать COMMUNITY/SHARED на других аккаунтах без отдельного staged rollout и health checks.
