# Tasks

## 1. Audit baseline and resilience alignment

- [x] 1.1 Document observed failure modes (missed inbox fan-out, presence TTL, generic FCM body, inbox GET clearing unread, admin composer Enter) in a short audit note under `support/docs/backend/` and verify it references the current consumers/services paths
- [x] 1.2 Align with or fold `fix-support-redis-channel-resilience` soft-fail broadcast approach into this change and verify `broadcast_to_conversation` / `broadcast_admin_inbox` no longer raise into HTTP/WS success paths when Redis is down (add or reuse regression tests)

## 2. Realtime delivery hardening

- [x] 2.1 Soft-fail channel-layer `group_send` errors in `support/services/realtime.py` and verify unit/integration tests assert message persistence + 200/201 when broadcast mocks fail
- [x] 2.2 Emit WebSocket `message.ack` (with persisted `public_id` payload) to the sender after successful `message.send` and verify consumer tests cover ack on success and error on empty body
- [x] 2.3 Confirm admin inbox WebSocket receives `conversation.updated` for REST and WS customer/admin posts and verify with channel-layer tests that inbox-only admin subscribers get the event
- [x] 2.4 Add optional send idempotency (`Idempotency-Key` / `client_message_id`) for REST + WS posts and verify same-key replay returns the original message without a duplicate row

## 3. Presence and online/offline sync

- [x] 3.1 Mark admin online/offline from `SupportAdminInboxConsumer` connect/disconnect and verify presence helpers report agent online while inbox WS is connected
- [x] 3.2 Enforce heartbeat refresh (`presence.ping`) against TTL and verify expired presence is treated as offline for FCM skip decisions
- [x] 3.3 Narrow admin offline-email skip toward conversation-scoped presence where practical and verify customer message still emails when no admin is on that thread
- [x] 3.4 Update frontend docs for ping interval, reconnect → online, and disconnect/session-expire → offline; verify doc examples match consumer event names

## 4. Notification preview and unread badge API

- [x] 4.1 Change customer FCM/inbox notification body to truncated admin message content (keep title + routing `data` keys) for replies and admin-initiated first messages; verify notification tests assert preview body and online-skip behavior
- [x] 4.2 Add customer unread summary endpoint that returns `conversation_public_id` + `customer_unread_count` without marking read; verify unread remains unchanged after the call
- [x] 4.3 Keep full inbox GET mark-read behavior and verify opening inbox zeros `customer_unread_count` while unread-summary then returns zero
- [x] 4.4 Document Chat button badge contract (use support unread API, never generic notifications badge) in `support/docs/frontend/support-inbox.md` and verify examples include the new endpoint

## 5. Admin composer contract

- [x] 5.1 Update frontend docs for Enter send, Shift+Enter newline, empty blocked, and in-flight duplicate-submit guard; verify the checklist is explicit for the admin Support Inbox UI
- [x] 5.2 If admin web UI lives in this workspace, implement composer keyboard/submit guards; otherwise file a client follow-up checklist item and verify backend empty-body rejection tests still pass

## 6. Regression and end-to-end verification

- [x] 6.1 Run support suite covering customer-initiated send, admin reply, admin-initiated start conversation, history, read status, and push scheduling; verify all relevant tests pass
- [x] 6.2 Execute a manual or scripted E2E checklist (two browsers/devices): live delivery both directions, reconnect resync via history, presence flips, push preview when offline, chat unread badge increment/clear; verify each checklist row is marked observed
- [x] 6.3 Update backend ops notes for Redis channel layer + presence TTL requirements and verify operators can follow the recovery steps when Redis is unavailable

## Workflow follow-up

- Archive this change after implementation review and client contract sign-off.
- If `fix-support-redis-channel-resilience` remains open with duplicated tasks, close or archive it to avoid double maintenance.
