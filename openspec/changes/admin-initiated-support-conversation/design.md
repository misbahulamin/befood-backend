# Design

## Context

The support chat stack (`support` app) already implements most of a two-way thread:

- `SupportConversation` has a `OneToOneField` to `CustomerProfile`, last-message metadata (`last_message`, `last_message_at`, `last_message_sender`), `customer_unread_count` / `admin_unread_count`, and status `open | closed | archived`.
- `SupportMessage` stores `sender_type` (`customer | admin | system`), the body, read flags, and `created_at`.
- `support/services/conversations.py::get_or_create_conversation(customer)` is the single get-or-create path; it is called only from the customer inbox (`GET /api/v1/support/inbox/`) and customer REST send (`POST /api/v1/support/messages/`).
- `support/services/messages.py::post_message(...)` is the shared write path: it validates/normalizes the body, sets read flags, updates last-message metadata and unread counters, and broadcasts `message.receive` to the conversation group plus `conversation.updated` to the admin inbox group.
- `support/services/notifications.py::schedule_offline_notifications(message)` runs on commit and sends the offline customer FCM/inbox alert (admin messages) or admin email (customer messages).
- `support/api/admin_views.py::AdminSupportConversationViewSet` is a verified-admin (`IsVerifiedAdmin`) viewset keyed by conversation `public_id` with `retrieve`, `reply`, and `set_status` actions. Every admin action requires an existing conversation.
- Admin customer selection already exists at `GET /api/v1/web/customers/` and `GET /api/v1/web/customers/{public_id}/` (lookup by `CustomerProfile.public_id`).

The gap: there is no path for an admin to create a conversation for a customer who has not messaged first, so proactive outreach is impossible. This change adds an admin-initiated start path while leaving the customer-initiated path intact.

## Goals / Non-Goals

**Goals:**

- Let a verified admin start (or resume) a customer's conversation by `CustomerProfile.public_id`.
- Allow the first admin message to be sent in the same call, persisted and delivered exactly like an admin reply (unread counters, timestamps, WS, offline FCM/inbox).
- Guarantee at most one conversation per customer (no duplicates), including under concurrent start calls.
- Reopen a `closed`/`archived` conversation when an admin starts it, when an admin messages it, or when a customer replies.
- Preserve the existing customer-initiated REST and WebSocket flows unchanged.
- Cover the contract with backend tests and update support docs.

**Non-Goals:**

- No new database columns or migration (the one-to-one constraint already enforces uniqueness).
- No change to the customer REST/WS message contracts or payload shapes.
- No new notification stack (reuse existing FCM/inbox/email helpers).
- No message editing/deletion, attachments, or images.
- Frontend implementation in the sibling `befood-frontend` repo is specified here but applied outside this OpenSpec root's edit scope.

## Decisions

### 1. Dedicated `start` action on the admin conversation viewset

Add `POST /api/v1/web/support/conversations/start/` as a `detail=False` action on `AdminSupportConversationViewSet` (`permission_classes = [IsVerifiedAdmin]`). Body:

- `customer_public_id` (required UUID) — the customer selected from the admin panel.
- `message` / `body` (optional, non-empty when present) — the admin's first message, using the same normalization/validation rules as `AdminReplySerializer`.

Flow: resolve `CustomerProfile` by `public_id` (404 if absent) → `get_or_create_conversation(customer)` → if `message` supplied, `post_message(sender_type=ADMIN, sender_user=request.user, ...)` + `schedule_offline_notifications` → return the conversation detail plus the created message (nullable) and a `created` flag.

Response status: `201 Created` when a new conversation (or new message) is created, `200 OK` when an existing conversation is reused with no new message. Body reuses `AdminConversationDetailSerializer` and `SupportMessageSerializer`.

**Alternatives considered:** Extend `reply` to accept a `customer_public_id` when no conversation exists (blurs the reply contract and requires two lookup modes); require a message on start (blocks "open chat then type"); a nested `/customers/{public_id}/conversation/` route (less discoverable, duplicates admin URL vocabulary). The dedicated optional-message `start` action covers both "open the chat" and "send the first message" with one endpoint.

### 2. Duplicate prevention via the existing one-to-one constraint plus conflict retry

`SupportConversation.customer` is already a `OneToOneField`, so the database enforces one conversation per customer. `get_or_create_conversation` uses `get_or_create`, which can still raise `IntegrityError` under a concurrent insert race. Harden it with a `try/except IntegrityError` that refetches the existing row, and reuse it from the start action. No migration is required.

**Alternatives considered:** Add a uniqueness migration (already implicitly present); advisory locks (heavier than needed for a single-row get-or-create).

### 3. Reopen on start and on new messages

Add a small helper (e.g. `reopen_if_terminal(conversation)`) that sets `status = open` when the current status is `closed` or `archived`. Invoke it:

- In the start action, before returning.
- In `post_message` when a `customer` or `admin` message is written to a terminal-status conversation, so a customer reply or admin message also reopens the thread.

Keep the status change and the message/last-message update inside the existing `transaction.atomic` in `post_message` so state stays consistent. `system` messages do not reopen.

**Alternatives considered:** Only reopen on start (leaves a customer reply stuck in `closed`); never reopen (violates two-way continuation); reopen only for `closed` and not `archived` (archived threads are still resumable per product intent).

### 4. Reuse the shared message pipeline for the first admin message

The start action calls `post_message`/`schedule_offline_notifications`; it does not write messages directly. That guarantees the admin-initiated message has the same read flags, `created_at`, unread-counter updates (`customer_unread_count += 1`), `last_message_sender=admin`, conversation WebSocket `message.receive`, admin inbox `conversation.updated`, and offline FCM/inbox behavior as an admin reply. Broadcast/notification failures remain best-effort and never roll back the stored message.

**Alternatives considered:** A bespoke insert path (duplicates logic and drifts from reply behavior).

### 5. Empty conversations remain hidden from the admin list by default

The existing admin list excludes `last_message_at IS NULL` unless `include_empty=true`. A start call with no message therefore does not appear in the list until a message is sent. This is acceptable because the start response returns the conversation `public_id`, which the frontend uses to open the chat directly; once the admin types, the normal `conversation.updated` fan-out moves it into the list. Document this in the frontend/ops notes rather than changing list filtering.

### 6. Customer flow stays unchanged

The customer inbox `get_or_create_conversation` already returns an admin-created conversation, and `mark_read_by_customer` already clears unread on open. The only customer-visible behavior change is `post_message` reopening a terminal conversation on a reply. No customer endpoint signatures change.

### 7. Frontend (sibling `befood-frontend`)

Add a "Message customer" action on the admin customer list/detail. It calls the start endpoint with the selected `customer_public_id` (with or without an initial message). On success, open the returned conversation `public_id` in the chat pane, connect the per-conversation WebSocket, and move/refresh the inbox list (the `conversation.updated` fan-out already handles move-to-top after a message). If start returns an empty reused conversation, allow the composer to send via the existing `reply`/WS path. Handle `401`/`403`/`404` and empty-message `400`.

## Risks / Trade-offs

- [Get-or-create race] → `IntegrityError` retry refetch; covered by a concurrency-style test.
- [Reopening archived threads surprises ops] → Intentional two-way continuation; documented in ops notes and surfaced in status transitions.
- [Empty started conversation hidden by default list] → Frontend opens by returned `public_id`; first message surfaces it via `conversation.updated`.
- [First-message push copy says "reply"] → Existing best-effort copy is reused; copy tuning is non-behavioral and can follow separately.
- [New endpoint shape] → Additive; no existing contract changes or migration.
- [Cross-repo delivery] → Backend contract lands first; frontend consumes it; acceptance requires both repos.

## Migration Plan

1. Deploy backend with the new `start` route/action and hardened get-or-create/reopen logic. No DB migration; existing data is untouched.
2. Deploy the frontend "Message customer" entry point after the backend is live.
3. Rollback: remove the route/action and reopen wiring via code rollback; no data cleanup needed (started conversations remain valid current behavior).

## Open Questions

None material. Notification copy specific to a first message (vs a reply) is left to a later, non-behavioral refinement.
