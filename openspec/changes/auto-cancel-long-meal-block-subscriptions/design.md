# Design

## Context

See `proposal.md` for motivation and `specs/long-meal-block-auto-cancel/spec.md` for the behavior contract. Observed baseline:

- Low-balance meal block is `CustomerProfile.meal_service_blocked_low_balance` plus `meal_service_blocked_at`. Inclusive Asia/Dhaka day count already exists as `_meal_block_days_for_customer` in `orders/services/meal_demand.py` (uncapped; null when not blocked).
- Dinner cutoff is the `MealOffSettings` singleton (`timezone` default `Asia/Dhaka`, `dinner_off_time` default 16:00). Admin edits it through the existing meal-off settings API. Saving it does not rewrite crontab.
- Production cron is UTC crontab installed by `scripts/cron/install_managed_cron.sh` inside `# BEGIN BEFOOD-MANAGED`. Wrappers source `_cron_env.sh`, flock, and append to `logs/`. Support auto-reply is already an every-minute line. Monthly delivery-fee billing is a frequent line whose command self-gates.
- `OrderWalletSettingsView` (`IsVerifiedAdmin`, `GET`/`PATCH /api/v1/.../order-wallet-settings/`) persists through `update_order_wallet_settings`. Monetary ordering is validated on the merged money fields only.
- Active subscription is unique per customer. `delivery_fee_method` is `per_meal`, `monthly`, or blank. Package free delivery is live `MealCategory.is_free_delivery`.
- Monthly fee state is `DeliveryFeePayment` (`payment_year`, `payment_month`, `status`, `amount`, `paid_at`). Paid rows are unique per customer and month. Reversed rows are excluded from the latest-row lookup.
- `cancel_subscription` is already idempotent for a cancelled row, skips cancellable scheduled slots, writes `SubscriptionCancellation`, and clears the meal-block flags. System callers that omit a reason code are stored as `temporary_pause`.
- Admin mail recipients are `resolve_funding_admin_emails()` (active superusers and verified `ADMIN` users). HTML mail uses `EmailMultiAlternatives` plus `user_management.services.email_branding`.
- Admin Settings UI is `befood-frontend` `AdminSettingsPage.tsx` bound to `orderWalletSettingsTypes.ts`. There is no existing due-customer report screen.

## Goals / Non-Goals

**Goals:**

- Add the duration setting and a self-gated daily pass that follows `dinner_off_time` without a web process editing crontab.
- Make cancel / hold / review / email decisions from live subscription, package, and `DeliveryFeePayment` rows.
- Keep one pass per target date idempotent across minute ticks and process restarts.

**Non-Goals:**

- Changing when a meal block is set or cleared by balance, recharge, or withdraw.
- Creating or retrying `DeliveryFeePayment` rows, debiting wallets, or editing per-meal and monthly billing code.
- A new admin due-customer page. The email is the report.
- Backfilling a target date whose gate was missed on an earlier business date.
- A new cancel-reason enum value.

## Decisions

### 1. Store the duration on `OrderWalletSettings`

**Choice:** `max_meal_block_days` `PositiveIntegerField`, default 45, `MinValueValidator(1)`. Expose it on `OrderWalletSettingsSerializer` and pass it through `update_order_wallet_settings`. Do not include it in the money-threshold ordering check. Leave customer wallet read payloads unchanged.

**Why:** The block this job measures is the low-balance meal stop, and that singleton is what Admin Settings already edits. `MealOffSettings` owns clock cutoffs, not block length.

**Alternatives:** New singleton — rejected (another settings round-trip). Put the integer on `MealOffSettings` — rejected (mixes cutoff clocks with a day count).

### 2. Every-minute crontab entry, gate inside the command

**Choice:** Add `* * * * *` for `scripts/cron/run_cancel_long_meal_block_subscriptions.sh`, which runs `manage.py cancel_long_meal_block_subscriptions`. The command loads `MealOffSettings` and computes `target = combine(business_today, dinner_off_time) - 1 hour` in that settings timezone (truncate dinner off to the minute). If local now is before `target`, exit without side effects. Otherwise run at most one pass for `business_today`.

Same-day catch-up is allowed: a host that misses 15:00 and is up at 15:06 still runs today's pass. A pass whose gate was yesterday is not run once today's local time is still before today's gate.

**Why:** Host cron is UTC and static. Rewriting crontab from the Django request would need the web user to own crontab and would fight the deploy installer. The support-auto-reply and monthly-billing jobs already use "frequent line, command decides." Changing `dinner_off_time` moves the gate on the next minute with no reinstall.

**Alternatives:** Fixed UTC hour in the installer — rejected (ignores admin dinner-off changes). Rewrite crontab on settings save — rejected (deploy installer would overwrite it, and the app user may not own crontab).

### 3. One ledger row per target business date

**Choice:** New `LongMealBlockCancelRun` in `orders` with unique `target_date`, status (`running` / `completed` / `failed`), counts, `email_state` (`not_required` / `sent` / `pending`), error text, and timestamps. Claim it with a unique insert or `select_for_update` before cancelling. Shell flock remains the cross-process guard, matching other wrappers.

A completed row makes later minute ticks no-ops. A failed row may resume: skip subscriptions already cancelled, and send the email only when `email_state` is not `sent` and the due list is non-empty. An empty due list sets `not_required` and completes so the job does not retry mail.

**Why:** Minute ticks and a crash after some cancels must not double-cancel or double-email. `cancel_subscription` alone does not remember that the email already went out.

**Alternatives:** Cache key only — rejected (lost on restart). One email row per customer — rejected (the contract is one message per pass).

### 4. Fee decision order, read-only

**Choice:** For each currently blocked customer with an active subscription, lock the subscription and re-check the block and day count inside the transaction. Then:

1. Package missing, or `is_free_delivery` unreadable → `manual_review`, no cancel.
2. `meal.is_free_delivery` is true → cancel. Ignore method and payments.
3. Method blank or not `per_meal` / `monthly` → `manual_review`.
4. `per_meal` → cancel. Do not read monthly payments.
5. `monthly`: latest `DeliveryFeePayment` for the customer with status other than `reversed`, ordered by `payment_year`, `payment_month`, then id.
   - Missing row, status `skipped`, or `amount` null → `manual_review`.
   - Status `paid` → cancel.
   - Status `pending`, `processing`, `failed`, or `requires_review` with a non-null amount → due list, no cancel.

Do not call the monthly billing service and do not insert payment rows. Due amount is the stored `amount`. Delivered-meal count is existing `OrderDelivery` rows with status delivered whose customer is the order or subscription customer and whose `service_date` falls in that `payment_year` / `payment_month`. Payment date shown in the email is `paid_at`, or `created_at` when `paid_at` is null, rendered in the meal-off timezone.

**Why:** This matches the live columns. "Latest payment month" is the latest billing period on `DeliveryFeePayment`, which is the only model that stores both a payment month and a delivery-fee status. Guessing a fee when the row or amount is missing would cancel or bill without evidence.

**Alternatives:** Use the latest wallet recharge month — rejected (no delivery-fee status on that row). Treat a missing payment as unpaid due — rejected (could email a customer who was never billed).

### 5. Cancel through `cancel_subscription`

**Choice:** Call `cancel_subscription` with `cancel_source=system`, `reason_code=other`, and reason text `Automatic cancellation after the low-balance meal block exceeded the configured maximum.` Do not pass `cancelled_by`. One customer failure is logged on the run and does not stop the loop.

**Why:** Slot skip, audit, and block clearing stay in the existing service. `other` plus explicit text avoids labeling this as `temporary_pause`, which is only the default when system callers omit a code. No new enum, so current cancel APIs stay valid.

**Alternatives:** New reason code — rejected (admin and client enums would need a migration for no extra behavior). Direct status update — rejected (skips slot and audit rules).

### 6. One HTML email to the existing admin set

**Choice:** After the customer loop, if the due list is non-empty and `email_state` is not `sent`, send one `EmailMultiAlternatives` (plain text plus HTML table) to `resolve_funding_admin_emails()`, using the existing brand colors. Include a count summary and the total of due amounts. Escape customer-supplied strings. If there are no recipients, log a warning, leave the run failed, and do not mark the email sent. Per-meal, free-delivery, and manual-review customers are not rows.

**Why:** Same recipient rule as wallet-threshold and unassigned-delivery digests. No new report API.

## Risks / Trade-offs

- [Risk] An every-minute process wakes Django once a minute. → Mitigation: return before queries when local time is before the gate; flock so overlaps do not stack; the pass itself is once per date.
- [Risk] A customer recharges and the block clears while the pass is running. → Mitigation: re-check the block and day count under the subscription row lock immediately before cancel.
- [Risk] Dinner off before 01:00 makes the gate fall on the previous clock date. → Mitigation: the ledger key is the business date of the dinner off, and "before the gate" uses the full datetime subtraction, not the clock hour alone.
- [Risk] Latest unpaid month may be older than the current calendar month if billing has not opened a new row. → Mitigation: that is the intended "last payment month" rule; absence of a row is manual review, not an invented current-month due.
- [Risk] Admin frontend lives outside this repo. → Mitigation: the API contract is additive on the admin settings endpoint; the UI task is limited to the existing Settings form and its types.

## Migration Plan

1. Ship the Django migration (`max_meal_block_days` default 45, plus the run table). Existing settings rows gain 45. No backfill of subscriptions.
2. Deploy application code. The pass does nothing until cron is installed and local time is at or after the gate.
3. Existing deploy already runs `install_managed_cron.sh` when that file is present. The new minute line appears on the next deploy. No workflow YAML edit.
4. Rollback: redeploy the previous installer so the managed block no longer contains the wrapper. Leave the column and run table in place. Subscriptions already cancelled stay cancelled; do not auto-restore them.

## Open Questions

None. Fee-month, schedule catch-up, and the strict `days > max` comparison are fixed above so the specs and tasks do not depend on a later product choice.
