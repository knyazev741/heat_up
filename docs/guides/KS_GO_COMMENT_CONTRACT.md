# KS GO channel-comment contract required by HitUp

## Verified evidence

HitUp successfully performs `joinChat`, `getChatHistory`, `readHistory` and `sendReaction` through KS GO.

A channel comment is a different operation. `sendMessage`, `sendMessageAndWaitReply`, and a direct `sendComment` probe currently return `CHAT_ADMIN_REQUIRED` for a normal member, even when:

- linked discussion membership is `kind=member`;
- `send_plain` and `send_messages` are allowed;
- `slowmode_enabled=false`;
- the linked peer includes its real `access_hash`.

This is not solved by using the parent channel username or by adding `top_msg_id`.

## Additional diagnostic evidence

A plain message to the linked Habr discussion was accepted (`sent=true`) with the same account, peer and access hash. Therefore the account is allowed to write there.

Reply attempts to the discussion root and to an ordinary user message returned `CHAT_WRITE_FORBIDDEN`. An explicit `comment_to` field returned HTTP 422 with `unexpected property: body.task.payload.comment_to`.

So the failing part is specifically the reply/comment operation, not basic membership or ordinary message sending.

## Required task contract

Expose a dedicated `sendComment` task (or an equivalent `comment_to` parameter in an existing task):

```json
{
  "account_id": 1159,
  "task": {
    "method": "sendComment",
    "payload": {
      "target": {
        "peer": {
          "id": 1493249585,
          "type": "channel",
          "access_hash": "<linked-discussion-access-hash>"
        }
      },
      "top_msg_id": 70282,
      "text": {
        "text": "Контекстный комментарий"
      }
    }
  },
  "deadline_secs": 90,
  "priority": "normal"
}
```

Semantics:

- `target.peer` is the linked discussion, not the parent broadcast channel.
- `top_msg_id` is the parent channel post id.
- The task posts a comment in the discussion thread for that post.
- It must work for an ordinary joined member who is allowed to write in that discussion.
- Return `message_id`, `sent`, and the task UUID.
- On failure, return the underlying Telegram error type instead of a generic `CHAT_ADMIN_REQUIRED` when the real cause is a missing comment operation.

If the linked peer is not yet joined, resolve it through the normal KS GO dialog/join flow and return its access hash. Do not require channel administrator rights for a normal comment.

## HitUp behavior until this exists

- `CHAT_ADMIN_REQUIRED` is a terminal failed action, not a retryable transport error.
- UNKNOWN is not retried blindly.
- Comment Episodes are admitted only when membership and `send_plain`/`send_messages` permissions are confirmed.
- Read, join, reaction and observation flows remain active.
