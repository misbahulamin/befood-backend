# Support Delayed Auto Reply (Backend)

## Quick summary

Messenger-style delayed acknowledgment: after a customer support message, if no admin replies within `delay_minutes`, the server posts a `system` auto-reply using during-hours or outside-hours templates (Asia/Dhaka), then fans out realtime + unread + offline FCM like a support reply.

| Piece | Location |
| --- | --- |
| Settings API | `GET/PATCH /api/v1/web/support/auto-reply-settings/` |
| Schedule / cancel | Hooked inside `post_message` via `transaction.on_commit` |
| Dispatch | `manage.py process_support_auto_replies` (+ minute cron) |
| Models | `SupportAutoReplySettings`, `SupportAutoReplyTemplateVersion`, `SupportAutoReplyPending` |

## Workflow

1. Admin configures settings (or uses seeded defaults: enabled, 10:00–22:00 Asia/Dhaka, delay 5, BeFood templates).
2. Customer posts a message (REST `/api/v1/support/messages/` or WebSocket `message.send`).
3. After commit, `schedule_auto_reply_if_needed` creates **one** `pending` row due at `now + delay_minutes`, unless disabled / pending exists / 24h cooldown.
4. Further customer messages while pending: **no new job, no timer reset**.
5. Admin reply: `cancel_pending_auto_reply` marks pending `cancelled`.
6. Cron (~1/min) runs `process_support_auto_replies`:
   - Race-safe claim (`claimed_at` + `claim_token`)
   - Re-check enabled, cooldown, admin-after-trigger
   - Select template at **send time** in Asia/Dhaka (`[open, close)`)
   - `post_auto_reply_message` → `sender_type=system`, `is_auto_reply=true`, body snapshot + template version FK
   - Increments `customer_unread_count`, updates last-message preview, broadcasts, schedules offline FCM/inbox
7. System auto-reply does **not** schedule another pending.

## Permissions

| Action | Who |
| --- | --- |
| Settings GET/PATCH | Verified admin |
| Schedule | System after customer message |
| Cancel | System after admin message |
| Dispatch | Cron / management command |

## Management command

```bash
python manage.py process_support_auto_replies
python manage.py process_support_auto_replies --dry-run
```

Cron wrapper: `scripts/cron/run_support_auto_replies.sh`  
Installer: `scripts/cron/install_managed_cron.sh` (`* * * * *` UTC).

## How to verify

```bash
python manage.py migrate support
python manage.py test support.tests.test_auto_reply support.tests.test_support_inbox
```

### E2E checklist

- [ ] Customer message → wait delay → auto-reply appears in mobile + admin (realtime)
- [ ] Admin reply before delay → no auto-reply
- [ ] Multiple customer messages → single pending, original due time
- [ ] After close (Asia/Dhaka) → outside-hours template
- [ ] Second auto-reply within 24h blocked
- [ ] Customer offline → FCM/`support_inbox` deep link still works
- [ ] Manual chat + presence unchanged
