# Design

## Context

See `proposal.md` for motivation. Current backend shape (observed):

- Persist + fan-out: `support/services/messages.py` → `broadcast_to_conversation` + `broadcast_admin_inbox`.
- WS: conversation consumer at `/ws/support/{id}/`; admin inbox consumer at `/ws/support/inbox/` (does **not** currently mark admin presence).
- Presence: Redis/cache TTL keys in `support/services/presence.py` (default TTL 60s); customer presence is conversation-scoped; agent set is a non-atomic cache list.
- Offline customer push: `notify_customer_of_admin_reply` uses fixed Bangla body `আপনার message এর reply এসেছে` and skips when `is_customer_present`.
- Customer `GET /api/v1/support/inbox/` always calls `mark_read_by_customer`, so there is no safe badge-poll API today.
- Overlap: open change `fix-support-redis-channel-resilience` already proposes soft-fail channel broadcasts — align implementation rather than duplicating.

Admin web + Flutter apps are out of this repo tree; this change owns backend behavior and frontend contracts in `support/docs/frontend/`.

## Goals / Non-Goals

**Goals:**

- Root-cause and fix missed live delivery, stale presence, generic push copy, missing chat badge API, and admin Enter-to-send contract.
- Keep one persistence path for REST and WS; preserve admin-initiated + customer-initiated flows.
- Soft-fail channel errors; add send ACK + optional idempotency; document reconnect/resync.
- End-to-end regression coverage on backend; contract checklist for mobile/admin clients.

**Non-Goals:**

- Replacing FCM/email stacks or inventing a second chat product.
- Message edit/delete, multi-conversation-per-customer, or read receipts beyond existing read flags/counters.
- Rewriting Flutter/admin UI frameworks in this repo (only contracts + any in-repo admin assets if present).
- Guaranteeing push when the device has no tokens / FCM misconfigured (best-effort remains).

## Decisions

### D1 — Soft-fail broadcasts (align with resilience change)

Wrap `group_send` in `support/services/realtime.py` so Redis/channel failures are logged and swallowed after DB commit. Prefer merging with `fix-support-redis-channel-resilience` tasks if still open; otherwise implement here.

**Alternatives:** Fail the HTTP request on broadcast error (rejected — causes “message lost” UX when DB actually saved).

### D2 — Admin inbox WS owns agent presence

On `SupportAdminInboxConsumer.connect`, call `mark_admin_online(user_id=…)` without conversation id; on disconnect, `mark_admin_offline`. Keep conversation-scoped admin set when on thread socket. Tighten offline-email skip to prefer conversation-scoped admin presence for “admin viewing this thread”, while agent-online for customers can use global agents key refreshed by inbox + conversation sockets.

**Alternatives:** App-wide presence channel for all users (deferred — heavier; heartbeat on existing sockets is enough for v1).

### D3 — Presence TTL + client ping contract

Keep TTL (~60–90s) but document mandatory `presence.ping` ≤ half TTL while any support socket is open. Optionally lengthen TTL slightly if mobile background timers are unreliable. Treat expired keys as offline for FCM skip.

**Alternatives:** Durable `is_online` DB column (rejected by existing presence spec).

### D4 — Customer push body = message preview

Change notification `body` to truncated `message.body` (same ~200 char preview style as admin email). Keep title `BeFood Support` and `data` routing keys stable (`type=support_reply`, `screen=support_inbox`, ids). Apply to admin replies and admin-initiated first message.

**Alternatives:** Separate data-only FCM with custom UI (more client work; preview in notification body matches WhatsApp-like request).

### D5 — Unread summary endpoint (no mark-read)

Add authenticated customer `GET /api/v1/support/unread/` (or `/support/inbox/unread/`) returning `{ conversation_public_id, customer_unread_count }` without creating side effects beyond get-or-create conversation if needed. **Do not** call `mark_read_by_customer`. Full `GET /support/inbox/` continues to mark read (document as “open chat”).

Chat button badge: poll/subscribe this counter; never use notifications inbox unread.

**Alternatives:** Query param `?mark_read=false` on inbox GET (rejected — easy to misuse and couples heavy history fetch to badge).

### D6 — WS send ACK + optional idempotency

After successful `post_message` in WS handler, `send_json` to the sender: `{ type: 'message.ack', payload: serialize_message(...) }`. Accept optional `Idempotency-Key` header on REST and `payload.client_message_id` / `idempotency_key` on WS; store short-lived mapping (cache or small table) per user+conversation+key → message public_id.

**Alternatives:** Rely only on group echo (rejected — sender may have excluded self or miss echo).

### D7 — Admin Enter-to-send

Backend already rejects empty bodies. Frontend docs + admin UI: Enter → send, Shift+Enter → newline, disable Send while in flight, optional idempotency key on retry. Implementation tracked under `support-admin-composer`; verify against actual admin frontend repo during apply.

### D8 — Delivery audit order

1. Prove persistence + counters. 2. Prove inbox WS + conversation WS fan-out. 3. Prove presence/heartbeat/FCM skip. 4. Prove push preview + unread API. 5. Regression admin-start + customer-start. 6. Client checklist for Enter + badge.

## Risks / Trade-offs

- [Stale “online” still skips push] → Heartbeat enforcement + expire-as-offline; never treat missing ping as online.
- [Idempotency store complexity] → Start with cache TTL keyed records; document limits; conflict on body mismatch.
- [Admin email skipped when any agent online] → Current `is_admin_present_on_conversation` ORs global agents; narrow skip for email to conversation-scoped presence where possible so other admins still get email if nobody is on that thread (trade-off: slightly more email).
- [Client repos not in tree] → Ship precise frontend docs + E2E checklist; block “done” on contract sign-off items in tasks.
- [Duplicate work with redis-resilience change] → Explicitly fold or supersede that change’s broadcast soft-fail tasks.

## Migration Plan

1. Deploy backend: soft-fail broadcast, presence on inbox WS, push preview, unread endpoint, WS ack, optional idempotency (backward compatible — new fields optional).
2. Update `support/docs/frontend/support-inbox.md` and backend ops notes.
3. Roll Flutter: preview notification handling (already shows body), chat badge on unread API, presence ping, reconnect resync.
4. Roll admin web: inbox WS always on, Enter-to-send, in-flight guard.
5. Rollback: feature flags not required if additive; revert notification body / unread route if needed independently.

## Open Questions

- Exact unread path naming (`/support/unread/` vs nested) — finalize during apply to match existing URL style.
- Whether admin offline email should ignore global agent presence entirely — default in D4/D2 toward conversation-scoped skip; confirm with ops if email volume spikes.
