# Proposal

## Why

Customers can stay meal-blocked for a low wallet balance indefinitely while their subscription remains active. Operations needs a daily, admin-configurable cutoff that cancels those subscriptions only after the real delivery-fee method and package free-delivery flag are checked, and that emails admins only the customers who still owe a monthly delivery fee.

## What Changes

- Add `max_meal_block_days` to the existing order-wallet settings singleton (default **45**, admin-editable positive integer). Cancel only when the current continuous low-balance block is **strictly longer** than this value.
- Measure that block the same way the product already does: `meal_service_blocked_low_balance` is true, `meal_service_blocked_at` is set, and the count is inclusive Asia/Dhaka calendar days through the business date. Customers who are not currently blocked, or whose block is not longer than the setting, stay subscribed.
- Run one new managed cron command every minute. It performs the cancellation pass only when Asia/Dhaka local time (from `MealOffSettings.timezone`) is at or after **dinner meal-off time minus one hour**, once per that target date. Changing `dinner_off_time` moves the gate without a new crontab hour and without rewriting crontab from the web process. Host cron stays UTC, same installer block as the other jobs.
- Before cancel, read the live subscription `delivery_fee_method` and the subscribed package `MealCategory.is_free_delivery`. Do not hardcode method or package names.
  - Free delivery: cancel with no delivery-fee payment check, and never treat the customer as fee-due.
  - `per_meal` and not free: cancel with no monthly fee check (per-meal fees are already taken on delivered meals).
  - `monthly` and not free: cancel only when the latest non-reversed `DeliveryFeePayment` for that customer is `paid`. If that row is an unpaid billing state, do not cancel and include the customer in the admin email. If the method, package, or payment row cannot be identified, do not cancel; log the case for manual review and do not guess.
- Send **one** HTML admin email per execution date when that unpaid monthly list is non-empty. Recipients are the existing verified-admin email set. The message includes a summary, total due, and one row per due customer (name, mobile, method, package, last payment amount and date, payment month, meals consumed in that month, wallet balance, due amount, payment status). Per-meal and free-delivery customers are omitted. A repeated run the same date does not send a second email or cancel again.
- Cancel through the existing `cancel_subscription` service (`cancel_source=system`) so slot skip, audit, and meal-block clearing stay on the current path. Do not debit wallets in this job and do not change per-meal deduction or monthly billing.

## Capabilities

### New Capabilities

- `long-meal-block-auto-cancel`: Daily eligibility, delivery-fee verification, idempotent system cancel, manual-review logging, and the admin monthly-due email for long low-balance meal blocks.

### Modified Capabilities

- `order-wallet-min-balance-settings`: The singleton gains admin-managed `max_meal_block_days` (default 45). It is not part of the monetary threshold ordering rule, and customers are not required to read it.
- `wallet-threshold-admin-frontend`: Admin Settings shows and saves the maximum meal-block duration next to the existing wallet thresholds.
- `managed-cron-install`: The managed installer registers the new every-minute wrapper inside the existing BeFood block without dropping current jobs.
- `managed-cron-runtime`: The new wrapper follows the existing venv, flock, and log pattern and runs the long meal-block command.

## Impact

- **Backend:** `OrderWalletSettings` plus its admin serializer/OpenAPI; a small run ledger for one execution per target date; a service plus management command; `scripts/cron/install_managed_cron.sh` and a new LF wrapper; HTML email via `resolve_funding_admin_emails()` and existing branding. Reads `MealOffSettings.dinner_off_time`, `CustomerSubscription.delivery_fee_method`, `MealCategory.is_free_delivery`, and `DeliveryFeePayment`. Calls `cancel_subscription`.
- **Admin frontend (`befood-frontend`):** Settings page field bound to the same order-wallet settings API. No new report screen; the email is the due-customer report.
- **Unchanged:** meal-stop set/resume rules, per-meal fee deduction, monthly billing pipeline, meal-off deadlines, and customer cancel APIs.
- **Docs/tests:** backend frontend note for the new settings field; tests for the eight operator scenarios (per-meal cancel, monthly paid cancel, monthly unpaid hold plus email, free delivery cancel, short block hold, replay idempotency, duration setting, dinner-off schedule shift).
