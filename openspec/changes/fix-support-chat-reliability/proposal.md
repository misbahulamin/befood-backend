# Proposal

## Why

Support chat already persists messages and fans out over WebSockets, but production behavior is unreliable: peers often miss live delivery, presence flips to offline while users are active, and customer push still says “reply এসেছে” instead of showing the message. Fixing delivery, presence, notification preview, chat-button unread, and admin Enter-to-send is required so admin-initiated and customer-initiated threads stay trustworthy end-to-end without regressing existing inbox features.

## What Changes

- Harden real-time delivery: reliable `message.receive` / `conversation.updated` fan-out, soft-fail channel-layer errors that do not roll back persistence, reconnect/resync guidance, and optional client send idempotency to stop duplicate posts on retry.
- Fix presence sync: heartbeat/TTL, mark admin online on inbox WebSocket (not only conversation socket), clearer online/offline on disconnect/session loss, and avoid false “online” that incorrectly skips offline notifications.
- Change customer support push copy to WhatsApp/Messenger-style **message body preview**; keep routing `data` keys; do **not** drive the chat badge from the generic notifications icon unread count.
- Expose a customer unread summary that returns `customer_unread_count` **without** marking messages read (today `GET /support/inbox/` clears unread on open, which blocks a chat-button badge).
- Document and require admin composer UX: Enter sends, Shift+Enter newline, empty blocked, in-flight duplicate submit prevented (frontend + contract; backend empty/idempotency support).
- Audit and regression-test customer-initiated, admin-initiated, history, read status, and push paths so prior chat features keep working.

## Capabilities

### New Capabilities

- `support-unread-badge`: Customer chat-button unread count from support conversation counters (not notification-inbox badge), including a read-safe summary API and clear-on-seen behavior when the chat is actually opened.
- `support-admin-composer`: Admin web chat composer contract — Enter send, Shift+Enter newline, empty reject, duplicate-submit guard — coordinated with backend send rules.
- `support-realtime-resilience`: Best-effort channel broadcasts, reconnect/resync expectations, and send idempotency so HTTP/WS persistence remains correct when Redis/channel layer or clients flake.

### Modified Capabilities

- `support-realtime-messaging`: Stronger delivery/sync expectations (ACK/resync, no silent loss, cross-worker fan-out remains Redis-backed in staging/prod).
- `support-typing-presence`: Presence correctness for admin inbox + conversation connections, heartbeat/TTL, reconnect online, and disconnect/session-expire offline.
- `support-message-notifications`: Customer FCM/inbox body MUST preview the admin message content; still skip push only when customer is truly present for that conversation.
- `customer-support-inbox`: Separate unread-for-badge from “open chat and mark read”; keep history/send/WS ACL intact.
- `admin-support-inbox`: Ensure admin list/live updates remain correct when agents use inbox WS; composer Enter-to-send documented for the admin panel.

## Impact

- Backend: `support/services/{messages,realtime,presence,notifications}.py`, `support/realtime/consumers.py`, customer/admin API serializers/views, tests, `support/docs/{frontend,backend}/`.
- Related open change `fix-support-redis-channel-resilience` overlaps soft-fail broadcasts — fold or align so work is not duplicated.
- Clients: Flutter customer app (push preview, chat-button badge, presence ping/reconnect) and admin web Support Inbox (inbox WS, Enter-to-send, live list). This repo ships contracts + backend; client code may live outside this tree but must follow updated frontend docs.
- Must not break: admin-initiated start conversation, customer-initiated thread, chat history, read flags, existing offline email to admins, FCM routing keys (`type`/`screen`/`conversation_public_id`/`message_public_id`).
