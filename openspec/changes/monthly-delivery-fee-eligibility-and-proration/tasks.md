# Tasks

## 1. Current-month meal eligibility gate

- [x] 1.1 Add a helper that detects whether a customer has at least one successful charged subscription meal delivery in a given Asia/Dhaka calendar month (exclude recharges, delivery-fee txns, failed/reversed/refunded meal payments) and verify with a focused unit/integration assertion for December with only a November charged meal
- [x] 1.2 Integrate the helper into automatic `attempt_monthly_delivery_fee_billing` so missing current-month meal success leaves/keeps `DeliveryFeePayment` PENDING with reason `NO_CURRENT_MONTH_MEAL`, performs no wallet debit, sends no success notification, and remains re-evaluable on a later run; verify with tests covering prior-month-only meal, current-month meal present, and recharge-without-meal
- [x] 1.3 Confirm per-meal delivery fee charging is untouched by this gate (existing per-meal test still passes or a short regression assertion)

## 2. First-time monthly proration

- [x] 2.1 Add helpers to (a) identify first-ever subscription activation via `CustomerSubscription` history and (b) compute pro-rata amount as `(full_amount * billable_days) / days_in_month` quantized to 0.01 using inclusive remaining days from `started_on`; verify unit cases for billable-day tables (1st, mid-month, last day) and Feb 28/29 / 30 / 31 month lengths
- [x] 2.2 Apply proration only for automatic monthly-method first-time billing after existing `price_monthly_fee` resolution; enrich `pricing_snapshot` / txn metadata with full fee, start date, days in month, billable days, daily fee, `proration_applied`; verify mid-month first subscriber deducts the expected amount (e.g. 310 → 200 for 12 Dec / 31 days)
- [x] 2.3 Verify returning subscribers (prior cancelled/active history) and first-time per-meal subscribers do not receive monthly proration; verify same-month package change does not double-apply first-time proration

## 3. Regression, docs, and required scenario suite

- [x] 3.1 Extend `wallet/tests/test_monthly_delivery_fee_billing.py` (or adjacent test module) to cover required scenarios: prior-month only, current-month meal, recharge only, first-time monthly pro-rata, first-time per-meal, returning subscriber, duplicate cron/paid uniqueness, free delivery, insufficient balance/retry, and multi-calendar-month proration; run the suite and confirm all pass
- [x] 3.2 Re-run existing monthly delivery-fee / delivery-fee settings tests to confirm no regressions in window, free delivery, residual balance, and duplicate paid protection
- [x] 3.3 Update `wallet/docs/backend/automated-delivery-fee-management.md` to document the current-month meal gate and first-time monthly proration (formula, exclusions, retry/unpaid skip behavior) and verify the doc matches implemented behavior

## Workflow follow-up

- Archive the change after review with `/opsx-archive` when implementation is accepted.
- Optionally sync new capability specs into `openspec/specs/` during archive/sync.
