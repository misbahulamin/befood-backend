# Tasks

## 1. Conversation service layer

- [x] 1.1 Harden `support/services/conversations.py::get_or_create_conversation` against the one-to-one race (`get_or_create` + `IntegrityError` refetch), and add a `get_customer_by_public_id` (or equivalent) lookup returning `None` for unknown ids; verify repeated/concurrent calls return a single conversation
- [x] 1.2 Add `reopen_if_terminal(conversation)` (set `status=open` when `closed`/`archived`) and call it from the start flow; verify a closed/archived conversation becomes `open`
- [x] 1.3 In `support/services/messages.py::post_message`, reopen a terminal conversation inside the existing transaction for `customer`/`admin` messages (not `system`); verify status becomes `open` after a reply and last-message updates stay correct

## 2. Admin start endpoint and serializers

- [x] 2.1 Add `AdminStartConversationSerializer` in `support/api/serializers.py` (`customer_public_id` required UUID; `message`/`body` optional with the same non-empty normalization as `AdminReplySerializer`); verify blank message is rejected
- [x] 2.2 Add `start` `detail=False` action to `AdminSupportConversationViewSet` with `IsVerifiedAdmin`: resolve customer by `public_id` (404 unknown), get-or-create conversation, optionally post an `admin` message via `post_message`, schedule offline notifications, and return conversation detail + optional message + `created` flag (`201` new / `200` reused)
- [x] 2.3 Add `extend_schema` documentation for the start action (request/response, tags) and confirm the route appears in the generated schema

## 3. Backend API, behavior, and notification tests

- [x] 3.1 API tests: start empty conversation (`201`), start with first message (`201`, one `admin` message, unread increment), reuse existing conversation (`200`, same `public_id`), unknown customer `404`, non-admin `403`, unauthenticated `401`, empty message `400`
- [x] 3.2 Customer inbox tests: admin-initiated message appears chronologically with `sender_type=admin` and unread count; customer reply appends to the same conversation `public_id` and increments admin unread; opening inbox clears customer unread and preserves timestamps/read flags
- [x] 3.3 Reopen tests: starting a `closed` conversation returns `open`; admin message to a `closed` conversation reopens it; customer reply to a `closed` conversation reopens it
- [x] 3.4 Notification tests: admin-initiated message triggers offline customer FCM/inbox when the customer is absent, skips push when the customer is present, and a send failure does not delete the conversation/message
- [x] 3.5 Realtime tests: the customer conversation group receives `message.receive` and the admin inbox group receives `conversation.updated` with `last_message_sender=admin` for a start-with-message call
- [x] 3.6 Duplicate test: two start requests for the same customer yield exactly one `SupportConversation` and the same `public_id`; run `python manage.py test support.tests` and verify pass

## 4. Backend docs

- [x] 4.1 Update `support/docs/frontend/support-inbox.md` with the `POST /api/v1/web/support/conversations/start/` contract, admin "Message customer" workflow, two-way initiation, reopen semantics, and offline FCM for the first admin message
- [x] 4.2 Update `support/docs/backend/support-inbox-ops.md` with start endpoint behavior, reopen-on-start/reply, and duplicate-prevention notes

## 5. Frontend admin entry point (`befood-frontend`, sibling repo)

- [ ] 5.1 Add a "Message customer" action on the admin customer list/detail that calls the start endpoint with the selected `customer_public_id` (optionally with an initial message)
- [ ] 5.2 On success, open the returned conversation `public_id` in the chat pane, connect the per-conversation WebSocket, and refresh/move-to-top the inbox list; support both an empty reused conversation and a start-with-message response
- [ ] 5.3 Handle `401`/`403`/`404` and empty-message `400`; do not create duplicate frontend threads for the same customer
- [ ] 5.4 Add/extend frontend tests (start action, open-and-send flow, error handling) and run lint/typecheck/tests

## 6. Integration acceptance

- [ ] 6.1 End-to-end smoke: admin starts a conversation with a message for a freshly registered customer → customer inbox shows it and an offline customer receives the push; customer replies → same thread; closing then admin-starting/customer-replying reopens it
- [ ] 6.2 Regression: the existing customer-initiated flow (inbox, REST send, WS send/typing/presence, admin reply/list/status) is unchanged and its tests still pass
