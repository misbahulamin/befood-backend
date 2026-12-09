# Design

## Context

See proposal.md for motivation. Support Inbox already has `SupportConversation` / `SupportMessage` with `sender_type` including `system`, shared `post_message`, WebSocket fan-out, presence, and offline FCM/email via `schedule_offline_notifications`. Admin Settings already hosts singleton sections (wallet, meal-off, referral, Instant Meal). Background work in this repo uses **managed cron + management commands** (`scripts/cron/`), not Celery. Sibling clients: admin Settings + Support bubbles in `befood-frontend`; customer Support Inbox in `befood_mobile` (already parses `system`).

Gap today: `post_message` for `system` does not bump `customer_unread_count`; notifications only fire for `admin`/`customer`; admin UI renders `system` as a centered chip (not a chat-like automated bubble).

## Goals / Non-Goals

**Goals:**
- Configurable delayed auto-reply with cancel-on-admin-reply, non-resetting wait, 24h cooldown, Asia/Dhaka hours, versioned templates, race-safe dispatch.
- Reuse support message + realtime + notification pipelines; extend them for auto-reply `system` delivery semantics.
- Admin Settings UI + client identification of automated messages.

**Non-Goals:**
- AI-generated replies, per-agent templates, or multi-language template packs.
- Celery / Redis queue introduction for this feature.
- Changing one-conversation-per-customer or deleting messages.
- Auto-reply for admin-initiated messages or recursive response to system messages.

## Decisions

### 1. Settings + versioned templates models

- **Choice:** Singleton `SupportAutoReplySettings` (pk=1 `load()` pattern like `OrderWalletSettings`) holding `is_enabled`, `open_time`, `close_time`, `delay_minutes`, and FKs to current during/outside `SupportAutoReplyTemplateVersion` rows. Separate `SupportAutoReplyTemplateVersion` with `slot` (`during_hours` | `outside_hours`), `version`, `body`, `created_at`.
- **Rationale:** Matches existing admin settings singletons; version rows keep history without mutating past text.
- **Alternatives:** Free-text only on settings (no versioning) — rejected (breaks history stability requirement). JSON blobs — rejected for weaker querying/auditing.

### 2. Pending job table + minute cron

- **Choice:** `SupportAutoReplyPending` with `conversation` (unique among `status=pending`), `trigger_message`, `scheduled_for`, `status` (`pending` | `cancelled` | `sent` | `skipped`), `claimed_at` / claim token, optional `sent_message`. Processor: `manage.py process_support_auto_replies` + `scripts/cron/run_support_auto_replies.sh` every minute in managed cron.
- **Rationale:** Survives process restarts; fits existing ops model; ±1 minute skew acceptable for default 5-minute delay.
- **Alternatives:** In-process `threading.Timer` — rejected (lost on restart). Celery ETA — rejected (not in stack).

### 3. Schedule / cancel hooks

- **Choice:** After successful customer `post_message` (REST + WS paths that already call it), `transaction.on_commit` → `schedule_auto_reply_if_needed(conversation)`. After successful admin `post_message`, cancel pending for that conversation. Do not schedule on `system`/`admin` sends.
- **Multiple customer messages:** If pending exists → no-op (do not update `scheduled_for`).
- **Cooldown:** Track `last_auto_reply_at` on conversation (or derive from last system auto-reply message metadata); skip schedule/dispatch inside 24h window.

### 4. Message shape and unread / notify

- **Choice:** Persist auto-replies as `sender_type=system` with body snapshot at send time + `template_version` FK (nullable) and/or `is_auto_reply` boolean metadata on the message (or a thin `SupportMessageMeta` / fields on `SupportMessage`). Extend `post_message` (or a dedicated `post_auto_reply_message`) so auto-reply system messages: increment `customer_unread_count`, set last-message preview, broadcast like human support traffic, and trigger customer offline notify (extend `schedule_offline_notifications` / `notify_customer_of_admin_reply` to accept auto-reply system messages without treating them as human admins).
- **Rationale:** Clients already understand `system`; admin can label automated; customers get chat-like delivery.
- **UI note:** Admin bubble should show automated chat-style (not only centered chip); mobile should show BeFood-side bubble for `system` auto-replies.
- **Alternatives:** Fake `admin` sender with flag — rejected (pollutes human-agent analytics / presence assumptions).

### 5. Hours evaluation

- **Choice:** Evaluate at **dispatch** time in `Asia/Dhaka`. Interval `[open, close)` on the same calendar day when `open < close`; when `open == close` treat as always-outside or always-inside only if documented—default product hours are 10:00–22:00 so `open < close`. Midnight-spanning (`open > close`) supported for future configs.
- **Rationale:** Spec requires send-time selection so a job scheduled in-hours can correctly send outside-hours copy if delay crosses the boundary.

### 6. Race / recursion / duplicates

- **Choice:** Claim due rows with conditional UPDATE (`status=pending` → processing/sent) inside a transaction; insert message only after claim; unique pending-per-conversation constraint; never schedule from system messages; idempotency key optional for processor retries.
- **Rationale:** Two cron workers must not double-send.

### 7. Admin API + frontend/mobile

- **Backend:** `GET`/`PATCH /api/v1/web/support/auto-reply-settings/` (verified admin, `X-Client-Type: web`).
- **Frontend:** New section on `AdminSettingsPage` mirroring referral/wallet settings hooks/API modules; tighten admin `SupportMessageBubble` automated labeling.
- **Mobile:** Ensure `system` auto-replies render as normal support-side chat (time + unread already via API); no new mobile settings UI.

### 8. OpenSpec / docs scope

Planning lives in `befood-backend` OpenSpec. Implementation tasks for sibling repos are tracked here; apply phase edits backend in-repo and coordinates FE/mobile via their trees + `support/docs/frontend/`.

## Risks / Trade-offs

- [Cron skew ±1 min] → Document delay as “at least N minutes”; optionally allow env for poll interval.
- [SYSTEM unread/notify behavior change] → Scope bump only to auto-reply path or explicit `is_auto_reply` so unrelated future system notices do not spam FCM.
- [Admin UI currently chips system messages] → Explicit FE task so long templates remain readable as chat + “Automated” label.
- [Cross-repo apply] → Backend can ship API first; FE/mobile follow same contract; feature flag via `is_enabled` default false until UI ready (seed default: enabled only after product confirms—**assume default enabled=true with documented defaults** once feature ships, or false until first admin save; prefer **default `is_enabled=true`** only after templates seeded—record in tasks: default **enabled** with provided copy to match product ask, toggle still available).
- [Overlap with in-flight support reliability work] → Hook only through `post_message` / notification helpers; avoid duplicating WS send paths.

## Migration Plan

1. Add models + migration; seed singleton + initial template versions with provided English copy.
2. Ship schedule/cancel/dispatch services + management command + tests with cron unregistered → safe no-op until installer updated.
3. Expose settings API; enable managed cron minute job.
4. Admin Settings UI + bubble label; mobile bubble polish.
5. Rollback: set `is_enabled=false` and/or remove cron line; pending rows stop dispatching; historical messages remain.

## Open Questions

None blocking planning. Product default for `is_enabled` on first migrate: **enabled=true** with the provided templates (admins can disable immediately).
