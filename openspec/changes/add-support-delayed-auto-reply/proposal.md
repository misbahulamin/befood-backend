# Proposal

## Why

Customers often message Support and wait with no acknowledgment while admins are busy or offline. A Messenger-style delayed auto-reply reassures them only when no human reply arrives in time, without spamming when agents are already responding.

## What Changes

- Add a **Support Auto Reply** settings surface (admin Settings page + verified-admin API) with enable toggle, support opening/closing hours (Asia/Dhaka), delay minutes, and during/outside-hours message templates (defaults match the BeFood copy provided in the request).
- Persist templates centrally with **versioning** so edits do not rewrite historical chat bodies; each sent auto-reply stores a durable body snapshot plus template/version metadata (no repeated free-text dedupe of every send as the sole source of truth).
- On customer support message create (REST or WebSocket), schedule a delayed auto-reply job using the existing managed-cron / management-command background pattern so dispatch continues when apps are closed.
- Cancel any pending auto-reply for that conversation when an **admin** reply lands before due time; do not reset or multiply schedules when the customer sends more messages while waiting.
- At dispatch time, re-check enablement, pending state, admin-reply cancellation, and a **24-hour per-customer** auto-reply cap; then post a `system` support message that fans out through existing realtime, unread, seen, and push paths (extended where system messages currently skip customer unread/FCM).
- Surface auto-replies in customer inbox like normal BeFood chat messages; mark them as automated in the admin Support Inbox without changing manual messaging, presence, or other chat features.
- Add backend tests plus cross-repo admin Settings UI and mobile/admin bubble identification work (sibling repos: `befood-frontend`, `befood_mobile`).

## Capabilities

### New Capabilities

- `support-auto-reply-settings`: Singleton Support Auto Reply configuration (enable, hours, delay, during/outside templates) with versioned templates and verified-admin GET/PATCH API.
- `support-delayed-auto-reply`: Schedule, cancel, cooldown, hours-based template selection, idempotent dispatch, and race-safe delivery of delayed auto-reply messages into Support Inbox.
- `support-auto-reply-settings-admin-ui`: Admin Frontend `/admin/settings` Support Auto Reply section (toggle, hours, delay, templates, save) wired to the settings API.

### Modified Capabilities

- `support-message-notifications`: Offline customer alerts MUST also cover dispatched auto-reply (`system`) messages, reusing the same FCM/inbox helpers (not a parallel stack).
- `admin-support-inbox`: Message history MUST allow admins to identify automated auto-replies (via existing `sender_type=system` and/or explicit automated metadata) without breaking human admin bubbles.
- `customer-support-inbox`: Customer-visible history MUST include auto-replies as normal chat messages with unread/read semantics consistent with admin replies.

## Impact

- **Backend (`befood-backend`)**: `support` models/services/API, managed cron script + management command, notifications for `system` auto-replies, docs under `support/docs/`, tests.
- **Admin frontend (`befood-frontend`)**: `AdminSettingsPage` new section; admin Support message bubble labeling for automated messages.
- **Mobile (`befood_mobile`)**: Support inbox bubble treatment so `system` auto-replies read as BeFood chat messages (not broken/unknown); push deep-link path unchanged.
- **Ops**: Register a frequent (≈1-minute) managed cron job to process due auto-reply pendings; no Celery dependency (project uses managed cron today).
- **Compatibility**: Additive APIs and message metadata; no breaking removal of existing support endpoints. Manual admin/customer messaging and presence remain unchanged.
