# Admin Support Inbox composer — client follow-up

The admin web UI is **not** in this backend repository. Implement these rules in the admin Support Inbox composer. Backend already rejects an empty body (`400`) and accepts an optional `Idempotency-Key`.

## Required behavior

- [ ] Enter sends the current draft (`message.send` on the conversation socket, or `POST .../reply/` if the socket is down).
- [ ] Shift+Enter inserts a newline and does not send.
- [ ] Empty or whitespace-only drafts are blocked in the UI. If one is submitted, show the `400` field error and do not clear the draft as sent.
- [ ] While a send is in flight, ignore extra Enter presses and disable the Send button.
- [ ] On retry of the same draft, reuse one `Idempotency-Key` (REST) or `client_message_id` (WebSocket) so the server returns the original message instead of a second row.
- [ ] Keep the page-level `/ws/support/inbox/` connection while the Support Inbox is open, and send `presence.ping` about every 30 seconds.

## Backend checks already covered

`python manage.py test support.tests.test_support_inbox.SupportRestAPITests.test_empty_message_rejected support.tests.test_chat_reliability.SupportReliabilityRestTests.test_empty_admin_reply_still_rejected`
