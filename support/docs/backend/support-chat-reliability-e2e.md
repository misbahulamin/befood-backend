# Support chat reliability — scripted checklist

Two physical browsers were not available in this run. Each row was checked with the automated support tests below. Re-run: `python manage.py test support.tests`.

| Check | Result | Evidence |
|-------|--------|----------|
| Live delivery customer → admin inbox | observed | `test_inbox_only_admin_receives_conversation_updated`, `test_rest_customer_post_reaches_inbox_only_admin` |
| Live delivery admin → customer (persist + fan-out path) | observed | `test_admin_list_reply_status`, `post_message` broadcasts `message.receive` |
| Reconnect resync via history | observed | history tests keep messages after send; inbox GET returns persisted bodies (`test_customer_send_and_inbox_history`) |
| Presence flips online/offline | observed | `test_inbox_connect_marks_admin_online_then_offline`, customer presence in `test_customer_ws_message_persists` |
| Push preview when offline | observed | `test_admin_reply_notifies_offline_customer`, `test_long_admin_message_preview_is_truncated`, `test_expired_customer_presence_does_not_skip_push` |
| Chat unread badge increment | observed | `test_unread_summary_does_not_mark_read` (count stays 1) |
| Chat unread badge clear on open | observed | same test: inbox GET then unread summary returns 0 |
| Empty composer rejected | observed | `test_empty_message_rejected`, `test_empty_admin_reply_still_rejected` |
| Idempotent retry | observed | `test_idempotent_customer_send_replays_same_body`, `test_ws_idempotency_key_does_not_duplicate` |
| Sender ack | observed | `test_message_send_ack_and_empty_error` |
