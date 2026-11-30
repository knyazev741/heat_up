# Passive Pilot — запуск и наблюдение

## Что проверено в production

Версия HitUp main и образа: `17a2713`.

Два реальных passive-only прогона завершились успешно:

| HitUp account_id | Admin session_id | Результат | Прочитано сообщений |
|---|---:|---:|---:|
| `212` | `9150` | 6/6 действий успешно | 13 |
| `216` | `9348` | 7/7 действий успешно | 16 |

Во всех результатах проверено: `reactions_sent=0`, `messages_saved=0`, нет `sponsored_ads_count`, нет join/send/profile update. Выполнялись только `read_messages`, `view_profile`, `idle`.

Это **проверенный read-only pilot**, а не доказательство полной логики, эффективности прогрева или внешней несвязываемости аккаунтов.

## Матрица готовности по утверждённой логике

| Режим | Статус |
|---|---|
| Passive read/view/idle по allowlist | **Разрешён и проверен** |
| Независимый behavior seed и ежедневный HMAC | Реализовано и покрыто offline-тестами |
| Continuous Program после detach | Реализовано в SQLite; завершение работы не создаёт `CLOSED` |
| Независимые planner/writer assignments | Реализовано в `warmup_model_assignments` |
| Episode/ActionIntent restart protection | Реализовано для open intents; UNKNOWN не ретраится |
| COMMUNITY, DM, группы, real-chat | **Не готово, выключено** |
| Join/membership rollout | **Не готово, выключено** |
| `PASSIVE_SHARED` во время работы | **Не готово, выключено** |
| Readiness/Handoff enforcement | **Не готово как полный контур; не включать как будто реализовано** |
| Cohort/A-B доказательство эффективности | Не измерено |

## Текущая production-конфигурация

```env
SCHEDULER_ENABLED=false
WARMUP_PILOT_ACCOUNT_IDS=212,216
WARMUP_PRIVATE_CONVERSATIONS_ENABLED=false
WARMUP_GROUP_CHATS_ENABLED=false
WARMUP_REAL_CHAT_PARTICIPATION_ENABLED=false
WARMUP_PASSIVE_SHARED_ENABLED=false
WARMUP_READINESS_ENFORCE=false
WARMUP_ORDER_COEXISTENCE=exclusive
```

`SCHEDULER_ENABLED=false` означает: автоматический цикл не запускается, прогон выполняется **только вручную** через `warmup-now` или прямой вызов `WarmupScheduler.warmup_account`.

Allowlist содержит внутренние `accounts.id`, а не Admin session IDs. В данном pilot: `212` и `216`.

## API keys и модели

Все секреты настраиваются только через `/root/heat_up/.env` или secret manager. Не передавайте их в warmup prompts, request body, логи или issue.

- `DEEPSEEK_API_KEY` — DeepSeek planner/writer. В текущем production присутствует.
- `TELEGRAM_API_BASE_URL` и `TELEGRAM_API_KEY` — Telegram session RPC. В текущем production присутствуют.
- `ADMIN_API_BASE_URL` — health/status lookup. Для авторизации Admin API используется `TELEGRAM_API_KEY`.
- `WARMUP_PLANNER_MODEL` и `WARMUP_WRITER_MODEL` — сейчас оба `deepseek-chat`, но назначения хранятся **независимо** по `(account_id, role)` в `warmup_model_assignments`.
- API token для HTTP endpoints хранится отдельно в `data/api_tokens.json`, не в LLM config.

Проверка наличия без вывода секретов:

```bash
docker exec heat_up_service python -c "from config import settings; print(bool(settings.deepseek_api_key), bool(settings.telegram_api_key))"
```

## Prompts и фактическая граница безопасности

Passive prompt в `llm_agent.py` разрешает только:

- `read_messages`
- `view_profile`
- `idle`

и запрещает join, message, reaction, profile update.

Prompt сам по себе не является safety boundary. Поэтому дополнительно в `executor.py`:

- resumed plan фильтруется по whitelist и запрещённые действия получают `skipped_passive`;
- reactions и Saved Messages не вызываются;
- sponsored fetch/view не вызывается;
- `mark_history_read` остаётся разрешённым как часть чтения;
- scheduler, legacy `/warmup*` и `/accounts/{id}/warmup-now` используют один allowlist;
- независимые social processors запрещены во время allowlist pilot.

В этом passive pilot writer текста не используется: генерируется только план чтения. Поэтому prompt не пишет публичные или личные сообщения.

## Запуск через HTTP API

Создайте операторский token один раз и сохраните его:

```bash
docker exec heat_up_service python manage_tokens.py create \
  --name "passive-pilot-operator" \
  --description "Manual passive pilot"
```

Запуск первого аккаунта:

```bash
curl -X POST http://127.0.0.1:8080/accounts/212/warmup-now \
  -H "Authorization: Bearer $PILOT_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"force": true}'
```

Запуск второго:

```bash
curl -X POST http://127.0.0.1:8080/accounts/216/warmup-now \
  -H "Authorization: Bearer $PILOT_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"force": true}'
```

Для другого аккаунта сначала нужен отдельный enrollment, health check и добавление его внутреннего `accounts.id` в `WARMUP_PILOT_ACCOUNT_IDS`. Не подставляйте Admin session ID в allowlist напрямую.

## Наблюдение поведения

Health и switch:

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/scheduler/status
curl http://127.0.0.1:8080/warmup-actions/status
```

Детали аккаунта и последние Episodes:

```bash
curl http://127.0.0.1:8080/accounts/212 \
  -H "Authorization: Bearer $PILOT_API_TOKEN"

curl http://127.0.0.1:8080/accounts/216 \
  -H "Authorization: Bearer $PILOT_API_TOKEN"
```

В `recent_warmup_sessions[].execution_summary.results` смотрите:

- тип Action и `success`;
- `messages_read`;
- `reactions_sent` — должно быть `0`;
- `messages_saved` — должно быть `0`;
- `sponsored_ads_count` — должно отсутствовать;
- `error`, `unknown`, `status=skipped_passive`.

Логи без вывода полного приватного текста:

```bash
docker logs --tail 200 heat_up_service
```

## Немедленная остановка

Через safety switch:

```bash
curl -X POST http://127.0.0.1:8080/warmup-actions/switch \
  -H "Authorization: Bearer $PILOT_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"paused": true, "reason": "manual passive pilot stop"}'
```

Или полностью остановить сервис:

```bash
docker stop heat_up_service
```

## Backup и rollback

Перед pilot создан SQLite backup: `/root/backups/heat_up/pre-b1ba9f5`.

Прежний образ сохранён в stopped container `heat_up_service_pre_b1ba9f5`. Не удаляйте его до завершения наблюдения. Не включайте scheduler, social/shared modes или readiness enforcement на основании только этих двух прогонов.
