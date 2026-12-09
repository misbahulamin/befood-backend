# Tasks

## 1. Models and settings API (backend)

- [x] 1.1 Add `SupportAutoReplyTemplateVersion`, singleton `SupportAutoReplySettings`, and `SupportAutoReplyPending` (plus any `SupportMessage` metadata fields / `last_auto_reply_at`) with migration seeding default hours 10:00–22:00 Asia/Dhaka, delay 5, enabled default per design, and the documented during/outside template bodies — verify `migrate` succeeds and `SupportAutoReplySettings.load()` returns defaults
- [x] 1.2 Implement verified-admin `GET`/`PATCH` auto-reply settings under `/api/v1/web/support/` with validation for delay, times, and non-empty templates, creating new template versions only when body text changes — verify API tests for 200/403/validation and version stability of unchanged templates
- [x] 1.3 Register models in Django admin (read-focused) and document the settings contract in `support/docs/frontend/` — verify doc lists fields, defaults, and example request/response JSON

## 2. Schedule, cancel, and dispatch (backend)

- [x] 2.1 Implement `schedule_auto_reply_if_needed` / `cancel_pending_auto_reply` services hooked after customer and admin `post_message` (REST + WebSocket paths), with no-op when disabled, when pending already exists (no timer reset), on system/admin triggers, and when 24h cooldown applies — verify unit/API tests cover these cases
- [x] 2.2 Implement due-job processor with Asia/Dhaka hours template selection, pre-send re-checks (enabled, pending, admin cancel, cooldown), race-safe claim, body snapshot + template version link, and `system` message creation that does not recurse — verify tests for during/outside templates, cancel-before-due, disable-at-dispatch, cooldown, and single-winner claim
- [x] 2.3 Extend auto-reply `system` delivery so customer unread increments, last-message preview updates, realtime broadcast runs, and offline customer FCM/inbox reuse existing helpers — verify unread + notification tests and that manual admin/customer flows still pass existing support tests
- [x] 2.4 Add `process_support_auto_replies` management command, `scripts/cron/run_support_auto_replies.sh`, and managed-cron installer entry (~every minute) following existing wrapper patterns — verify command dry-run/processing locally and installer block lists the new job
- [x] 2.5 Add backend docs under `support/docs/backend/` for auto-reply workflow and update `support/docs/frontend/support-inbox.md` for `system` auto-reply identification — verify docs match implemented endpoints and behaviors

## 3. Admin Settings UI and inbox labeling (frontend sibling)

- [x] 3.1 In `befood-frontend`, add Support Auto Reply API client + hooks and a Settings section on `/admin/settings` (toggle, open/close time, delay, during/outside templates, save) — verify load/save against the backend settings API and client-side empty/invalid feedback
- [x] 3.2 Update admin `SupportMessageBubble` (and types if needed) so auto-reply `system` messages are identifiable as automated while remaining readable as chat — verify UI shows automated labeling without changing human admin bubbles

## 4. Mobile customer inbox (mobile sibling)

- [x] 4.1 In `befood_mobile`, ensure `system` auto-replies render as BeFood-side chat messages with time/unread consistent with support replies (no broken/unknown sender handling) — verify widget/cubit tests or manual checklist against a dispatched auto-reply
- [x] 4.2 Confirm existing support push deep-link (`support_inbox`) opens the conversation when an auto-reply FCM arrives — verify routing still lands on Support Inbox

## 5. Integration verification

- [x] 5.1 End-to-end check: customer message → wait delay → auto-reply appears realtime on mobile/admin; admin reply before delay cancels; multi-message wait does not multiply/reset; outside-hours template after close; second auto-reply blocked within 24h; push when customer offline — verify against checklist in `support/docs/backend/` (or e2e notes) without regressing manual chat/presence
