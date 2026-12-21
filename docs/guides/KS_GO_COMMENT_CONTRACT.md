# KS GO channel-comment contract (implemented)

## Current support

`sendMessage` supports an optional `comment_to` field:

```json
{
  "request_id": "<uuid>",
  "account_id": 1148,
  "task": {
    "method": "sendMessage",
    "payload": {
      "target": {"domain": "tsoikinrecipes"},
      "comment_to": 455,
      "text": {"text": "Контекстный комментарий"}
    }
  },
  "deadline_secs": 90,
  "priority": "normal"
}
```

The worker resolves the parent post to its linked discussion using
`messages.getDiscussionMessage`, chooses the smallest message ID in the
response (the thread root), and sends a normal `messages.sendMessage` reply to
that root in the linked discussion peer.

## Verified evidence

- KS GO account `1148` (`@tsoikinrecipes`, post `455`):
  `message_id=1441`, `sent=true`, task UUID
  `01a297da-61c5-733f-96ba-62c3855afb94`.
- The comment is visible in linked discussion `2535381795` as outgoing reply
  to root `1393`.
- KS GO account `1167` (`@habr_com`, post `70326`):
  `message_id=246778`, outgoing reply to discussion root `246774`.
- `request_id` is accepted by task creation and preserved in task identity.

## Important implementation details

- `messages.getDiscussionMessage` returns messages in decreasing ID order.
  The root is the **minimum** message ID, not `messages[0]` (Telethon uses
  `min(r.messages, key=id)`).
- HitUp sends `comment_to` with the **parent channel** as `target`; KS GO
  resolves the linked peer and access hash itself.
- HitUp stores/persists `linked_chat_id` on the target and verifies
  `kind=member` plus `send_plain`/`send_messages` rights before commenting.
- A successful comment records one-shot completion with
  `thread_epoch = max(1, work_fence)` (warmup accounts can have `work_fence=0`).
- `CHAT_ADMIN_REQUIRED`, `CHAT_WRITE_FORBIDDEN` and other Telegram errors
  remain terminal failures; UNKNOWN is not retried blindly.
- KS GO production worker deployment for this fix:
  `pylakey/ks-worker:228-0.130.1-da93f172`.
- HitUp production deployment: `heat_up:d6a0b63`.

## Regression tests

- `worker/gotd/client/discussion_message_test.go`:
  lowest message ID is selected as discussion root.
- `worker/gotd/client/comment_to_cases_test.go`: comment_to transport cases.
- HitUp `tests/unit/warmup/test_ks_go_executor.py`: `comment_to` payload and
  dispatch target propagation.
- HitUp `tests/unit/warmup/test_full_runtime.py`: linked chat resolution,
  permissions, and one-shot recording with zero work fence.
