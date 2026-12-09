# Support Chat Reliability — Failure Mode Audit

Short audit of observed production issues and the code paths that cause them.
Implementation lives under `fix-support-chat-reliability` (folds soft-fail work from
`fix-support-redis-channel-resilience`).

## Observed failure modes

| Symptom | Root cause (observed) | Primary paths |
|---------|----------------------|---------------|
| Peer / admin list misses live update | `group_send` raises when Redis/channel layer is down; exception can bubble into HTTP/WS success paths after DB commit | `support/services/realtime.py` → `broadcast_to_conversation`, `broadcast_admin_inbox`; called from `support/services/messages.py` |
| Admin list only updates if conversation socket open | Inbox fan-out exists, but agents who never join `/ws/support/inbox/` (or lose Redis) miss `conversation.updated` | `SupportAdminInboxConsumer` in `support/realtime/consumers.py`; `broadcast_admin_inbox` |
| Presence flips to offline while user is active | Presence keys use short TTL (`SUPPORT_PRESENCE_TTL_SECONDS`, default 60s); clients that skip `presence.ping` expire; inbox WS did not mark admin online | `support/services/presence.py`; `SupportConversationConsumer` / `SupportAdminInboxConsumer` |
| Customer push says generic “reply এসেছে” | Hard-coded Bangla body in offline notify | `support/services/notifications.py` → `notify_customer_of_admin_reply` |
| Chat button cannot show unread safely | `GET /api/v1/support/inbox/` always calls `mark_read_by_customer`, clearing `customer_unread_count` | `support/api/views.py` → `CustomerInboxView.get`; `support/services/messages.py` → `mark_read_by_customer` |
| Admin Enter-to-send flaky / duplicate submits | Composer contract is frontend-only; backend already rejects empty bodies but optional idempotency was missing | Admin UI (out of this repo); `post_message` / empty-body validation |

## Soft-fail alignment

`fix-support-redis-channel-resilience` proposed wrapping `group_send` so Redis errors
are logged and swallowed. That approach is implemented in this change inside
`support/services/realtime.py`. Prefer archiving the older change after deploy to
avoid duplicate maintenance.

## Related consumers / services

- Persistence + fan-out: `support/services/messages.py`
- Channel helpers: `support/services/realtime.py`
- Presence TTL: `support/services/presence.py`
- Offline FCM/email: `support/services/notifications.py`
- WS: `support/realtime/consumers.py` (`SupportConversationConsumer`, `SupportAdminInboxConsumer`)
- Customer REST: `support/api/views.py`, `support/api/urls.py`
- Admin REST: `support/api/admin_views.py`
