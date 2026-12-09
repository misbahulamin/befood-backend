# Proposal

## Why

Support chat can currently begin only when a customer sends the first message. `GET /api/v1/support/inbox/` and `POST /api/v1/support/messages/` are the only paths that call `get_or_create_conversation`, and every admin endpoint (`/api/v1/web/support/conversations/{public_id}/reply/`, status, detail) requires an already-existing `SupportConversation` `public_id`. As a result, an admin cannot proactively message a newly registered customer — for a welcome message, an order follow-up, or service outreach — until that customer happens to open the chat and write first. This one-directional initiation blocks proactive support and leaves fresh registrations unreachable from the admin panel.

## What Changes

- Add a verified-admin endpoint that starts a support conversation for a selected customer (`customer_public_id`): create the `SupportConversation` if it does not exist, otherwise reuse the existing one (no duplicate threads).
- Allow the admin's first message to be sent in the same start call (optional body). It is persisted as an `admin` message with correct timestamp and read state, broadcast over the existing conversation WebSocket, delivered to the customer's chat inbox, and pushed as an offline FCM/inbox alert through the existing message pipeline.
- Reopen a `closed`/`archived` conversation when an admin starts or continues it, and when a customer replies, so two-way initiation never leaves a thread stuck in a terminal state.
- Preserve the existing customer-initiated flow unchanged: customer inbox, customer REST send, WebSocket `message.send`, and all current admin list/detail/reply/status behavior remain intact.
- Document the new endpoint and the two-way initiation flow in the support frontend/backend docs.
- Frontend (sibling `befood-frontend`): add a "Message customer" action on admin customer list/detail that calls the start endpoint and opens the conversation.

## Capabilities

### New Capabilities

- None. The behavior extends capabilities that already own support inbox and notification contracts.

### Modified Capabilities

- `admin-support-inbox`: Adds an admin-initiated conversation start contract keyed by customer `public_id`, including optional first message, duplicate prevention, and reopening closed threads.
- `customer-support-inbox`: Clarifies that the customer's single inbox surfaces a conversation created by an admin before the customer's first message, with read/unread and history intact.
- `support-message-notifications`: Clarifies that an admin-initiated first message (not only a reply to an existing thread) triggers the existing offline customer FCM/inbox alert.

## Impact

- Backend (`befood-backend`): `support/services/conversations.py` (start/create and reopen helpers), `support/api/admin_views.py` (new `start` action on the admin conversation viewset), `support/api/serializers.py` (start request serializer), `support/services/messages.py` (reopen-on-message semantics), `support/tests/`, and `support/docs/` (frontend + backend ops notes).
- API: additive verified-admin `POST /api/v1/web/support/conversations/start/`; existing REST and WebSocket contracts are unchanged and backward compatible.
- Data: no new columns or migration required — the existing `OneToOneField` on `SupportConversation.customer` already enforces one thread per customer; the start path reuses it for duplicate prevention.
- Frontend (`befood-frontend`, sibling repo — specified here, applied outside this OpenSpec root's edit scope): customer list/detail "Message customer" entry point and chat open flow.
