# Long meal-block auto-cancel

## Quick summary

Daily job cancels active subscriptions whose **current** low-balance meal block is
strictly longer than `OrderWalletSettings.max_meal_block_days` (default 45), after
checking live delivery-fee method and package free-delivery. Unpaid monthly
customers stay subscribed and appear on one admin HTML email.

| Piece | Detail |
|-------|--------|
| Setting | `OrderWalletSettings.max_meal_block_days` (admin GET/PATCH order-wallet-settings) |
| Command | `manage.py cancel_long_meal_block_subscriptions` |
| Cron | `scripts/cron/run_cancel_long_meal_block_subscriptions.sh` every minute |
| Gate | Asia/Dhaka (or `MealOffSettings.timezone`) at/after `dinner_off_time - 1 hour` |
| Ledger | `LongMealBlockCancelRun` unique on `target_date` |

## Eligibility

A customer is evaluated only when:

1. Subscription status is `active`
2. `meal_service_blocked_low_balance` is true and `meal_service_blocked_at` is set
3. Inclusive business-calendar days from block start through the target date are
   **strictly greater** than `max_meal_block_days`

Day count matches `_meal_block_days_for_customer` (uncapped inclusive Asia/Dhaka days).

Exact maximum (e.g. 45 when max is 45) stays subscribed. Not currently blocked → skip.

## Schedule gate

- Host cron is UTC every minute; the command decides.
- Gate = `combine(business_today, dinner_off_time truncated to minute) - 1 hour`
- Before gate → no cancels, no email, no ledger claim
- At/after gate → at most one completed pass for that business date
- Changing `dinner_off_time` moves the gate on the next minute (no crontab rewrite)
- Missed yesterday is **not** backfilled while today is still before today's gate
- Same-day catch-up is allowed (e.g. 15:06 after a 15:00 gate)

## Fee matrix (read-only)

Under a subscription row lock, re-check block + day count, then:

| Condition | Action |
|-----------|--------|
| Package missing / `is_free_delivery` unreadable | Manual review log; no cancel; no email row |
| `meal.is_free_delivery` true | Cancel; ignore method and payments |
| Method blank or not `per_meal`/`monthly` | Manual review |
| `per_meal` (not free) | Cancel; no monthly payment check |
| `monthly` + latest non-reversed payment `paid` | Cancel |
| `monthly` + unpaid (`pending`/`processing`/`failed`/`requires_review`) with amount | Stay active; due-email row |
| `monthly` + missing payment / `skipped` / null amount | Manual review |

Latest payment = non-`reversed` `DeliveryFeePayment` for the customer ordered by
`payment_year`, `payment_month`, then `id` descending.

This job never debits wallets and never creates `DeliveryFeePayment` rows.

## Cancel path

Uses `cancel_subscription` with:

- `cancel_source=system`
- `reason_code=other`
- reason text: `Automatic cancellation after the low-balance meal block exceeded the configured maximum.`

Slot skip, `SubscriptionCancellation` audit, and meal-block clearing stay on that path.

## Admin due email

Sent once per target date when the due list is non-empty, to
`resolve_funding_admin_emails()`. Columns:

- name, mobile, method, package
- last payment amount and date (`paid_at` or `created_at`, meal-off TZ)
- payment month (`YYYY-MM`)
- delivered meals in that month (`OrderDelivery` status delivered)
- wallet balance, due amount, payment status

Summary includes customer count and total due. Per-meal and free-delivery
customers are omitted. Empty due list → `email_state=not_required`, no send.
`email_state=sent` → resumed runs do not send again.

## Idempotency

`LongMealBlockCancelRun` unique on `target_date`. Completed → later minute ticks
are no-ops. Failed may resume: skip already-cancelled subscriptions; send email
only when `email_state` is not `sent`.

## How to verify

```bash
python manage.py test orders.tests.test_long_meal_block_cancel orders.tests.test_order_eligibility
```
