# Proposal

## Why

Automatic monthly delivery-fee billing can charge customers who have not consumed any meal in the current Asia/Dhaka calendar month (only prior-month meal activity), and first-time monthly subscribers who join mid-month may be charged a full monthly fee even though they receive only a partial month of service. Both gaps create unfair deductions while the rest of the delivery-fee system already works correctly.

## What Changes

- Add a **current-month successful meal payment** eligibility gate to automatic monthly delivery-fee billing: if the customer has no eligible successful meal payment/consumption in the billing month (Asia/Dhaka), skip deduction without marking the month paid and without sending a success notification; leave the billing record retryable on later cron runs.
- Treat only reliable meal consumption sources as eligibility (e.g. charged subscription meal deliveries / successful meal payment ledger rows). Do **not** count wallet recharges, delivery-fee transactions, failed/reversed/refunded meal payments.
- Add **first-time subscriber monthly pro-rata** for automatic monthly billing only: when the customer’s first-ever successfully activated subscription uses the monthly delivery-fee method, charge `full_monthly_fee / days_in_month * remaining_billable_days` (inclusive of `started_on` through month end). Persist proration inputs in existing billing/transaction snapshot metadata.
- Do **not** apply pro-rata to per-meal method, returning subscribers (any prior active/cancelled subscription history), or mid-month package changes that are not the customer’s first-ever activation.
- Preserve existing pricing tiers, free-delivery skip, wallet residual checks, billing window, cron schedule, recharge retry, duplicate paid uniqueness, notifications, APIs, and admin settings. No new cron job. Prefer no schema migration if `pricing_snapshot` / `metadata` JSON is sufficient.

## Capabilities

### New Capabilities

- `monthly-delivery-fee-current-month-eligibility`: Gate automatic monthly delivery-fee deduction on at least one successful meal payment/consumption in the Asia/Dhaka billing month, without marking unpaid skips as paid.
- `monthly-delivery-fee-first-month-proration`: Pro-rate the full monthly fee for first-ever monthly-method subscribers based on remaining calendar days from subscription start through month end.

### Modified Capabilities

- (none — automated monthly billing requirements live in the unarchived `add-automated-delivery-fee-management` change and were never synced into `openspec/specs/`; this change introduces focused new capabilities for the two new rules)

## Impact

- **Primary code:** `wallet/services/monthly_delivery_fee_billing.py` (eligibility + amount calculation inside `attempt_monthly_delivery_fee_billing` / pricing helpers).
- **Supporting reads:** `orders.models.OrderDelivery` (+ meal payment ledger linkage) for current-month meal success; `orders.models.CustomerSubscription` history (`started_on` / prior rows) for first-time detection.
- **Persistence:** Prefer enriching `DeliveryFeePayment.pricing_snapshot` / wallet txn `metadata` (full fee, daily fee, billable days, proration flags, skip reason). Avoid new columns/migrations unless audit proves JSON insufficient.
- **Cron / commands:** Existing `process_monthly_delivery_fee_billing` and recharge retry (`schedule_pending_billing_retries_after_recharge`) unchanged in schedule and entry points.
- **Out of scope / unchanged:** Per-meal delivery fee charging, admin settings APIs, free-delivery package rules, notification templates (except not firing success on skipped eligibility), customer-facing subscribe APIs.
- **Tests:** Extend `wallet/tests/test_monthly_delivery_fee_billing.py` (and helpers as needed) for the ten required scenarios; regression-run existing monthly delivery-fee tests.
- **Docs:** Update `wallet/docs/backend/automated-delivery-fee-management.md` with the two rules after implementation.
