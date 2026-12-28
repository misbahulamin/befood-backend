# Design

## Context

See proposal.md for motivation. Automatic monthly billing already lives in `wallet/services/monthly_delivery_fee_billing.py` (`attempt_monthly_delivery_fee_billing`, batched by `process_monthly_delivery_fee_billing_batch` / management command `process_monthly_delivery_fee_billing`). Observed facts:

- Eligibility today: active monthly-method subscription, free-delivery skip, automation flag, billing window, wallet freeze/min balance/next-meal residual, unique paid-per-customer-month constraint, `select_for_update` on `DeliveryFeePayment`.
- Pricing today: `price_monthly_fee` → `estimate_fee_for_customer` (meal period + sub-location tiers). Amounts are not hardcoded in the billing worker.
- Meal success source of truth: subscription `OrderDelivery` rows with `payment_status=charged` and a linked wallet meal debit (`purpose=meal_delivery` via `orders.services.meal_payment`). Recharges are separate wallet credits and must not qualify.
- Subscription history: `CustomerSubscription` has `started_on`, `status` (`active`/`cancelled`), and at most one active row per customer. Prior cancelled rows remain for history.
- Persistence already available: `DeliveryFeePayment.pricing_snapshot` and `metadata` JSONFields; wallet txn `metadata`. No migration required for the audit fields listed in the proposal.
- Retry: insufficient-balance/residual paths leave `PENDING` + optional `next_retry_at`; recharge schedules retry. Cron re-iterates all active monthly subscriptions regardless of prior skip.

## Goals / Non-Goals

**Goals:**

- Insert a current-month meal-success gate into the automatic monthly billing attempt path before debit.
- Apply first-month calendar pro-rata only for first-ever monthly-method activations, after existing full-fee pricing.
- Keep skips unpaid/retryable; enrich snapshots for audit; extend existing tests.

**Non-Goals:**

- Rebuilding delivery-fee automation, new cron jobs, admin setting changes, per-meal fee changes, API contract changes, or schema migrations unless JSON proves insufficient.
- Changing manual override with explicit `amount_override` (admin-supplied amount remains authoritative).
- Changing free-delivery, billing window, residual checks, notifications content (beyond not notifying on unpaid skips).

## Decisions

### 1. Meal eligibility source = charged OrderDelivery in billing timezone month

- **Choice:** Treat a customer as meal-eligible for `(year, month)` when at least one `OrderDelivery` exists for that customer’s subscription(s) with `payment_status=charged`, non-null `wallet_transaction_id`, and a business date in that Asia/Dhaka month. Prefer `service_date` in the billing timezone month (meal consumption day). Exclude failed payment rows; delivery-fee wallet types never qualify; recharges never qualify.
- **Why:** Matches the live meal-payment write path and avoids counting wallet top-ups.
- **Alternatives:** Query `WalletTransaction` by `purpose=meal_delivery` only — workable fallback if delivery rows are incomplete, but primary check stays on charged deliveries. Guest-meal prepaid rows are out of monthly subscriber billing eligibility unless they share the same charged-delivery path (they do not for subscription monthly fee).

### 2. Missing meal → PENDING + machine reason, not PAID / not success notify

- **Choice:** On automatic attempts, if no current-month meal success, mark/keep `DeliveryFeePayment` as `PENDING` with `failure_reason=NO_CURRENT_MONTH_MEAL` (constant), do not debit, do not notify. Do **not** use `SKIPPED`/`PAID`. Later cron/retry re-enters the same attempt function.
- **Why:** Spec requires unpaid + retryable; `PENDING` already participates in recharge retry filters for balance reasons and is re-attempted by the subscription iterator. Using `SKIPPED` would blur permanent skips (free delivery / not monthly).
- **Alternatives:** `SKIPPED` with a distinct reason — rejected to keep permanent vs temporary skips clear.

### 3. Gate applies to automatic path; manual amount_override unchanged

- **Choice:** Enforce the meal gate when `source=AUTOMATIC`. Manual deduct with `amount_override` continues to bypass pricing and this gate (ops override). Manual without override may still price via the shared function — apply the meal gate only for automatic to match the stated cron problem; document that ops manual remains an escape hatch.
- **Why:** Proposal targets automatic unfair charges; existing admin override must stay usable.

### 4. First-time detection via earliest CustomerSubscription

- **Choice:** Customer is first-time iff their earliest subscription row (by `started_on`, then `id`) is the currently billed subscription’s first activation month context: specifically, no other `CustomerSubscription` exists with an earlier `started_on`/`id`. Any prior row (active or cancelled) means returning. Proration applies only when billing `(year, month)` equals the Asia/Dhaka calendar month of that first subscription’s `started_on`, method is monthly, and no prior paid monthly fee for that month already exists (duplicate protection already handles paid).
- **Why:** History table is the durable activation record; `started_on` is the service start used elsewhere for slot generation.
- **Alternatives:** “No cancelled rows ever” vs “only count ACTIVE historically” — rejected; cancelled still means they subscribed before. Package change mid-month creates a new row after cancel of previous → returning / not first-time for a second proration.

### 5. Pro-rata math after existing `price_monthly_fee`

- **Choice:** Resolve `full_amount` via existing pricing. Then:
  - `days_in_month = calendar.monthrange(year, month)[1]`
  - `daily = full_amount / days_in_month` (Decimal with existing money quantize to 0.01 at final amount; decide: quantize final only to avoid drift — `quantize` final `daily * billable_days`)
  - `billable_days = days_in_month - started_on.day + 1` clamped to `[1, days_in_month]` when `started_on` falls in the billing month
  - If first-time but `started_on` is before the billing month (edge: first sub started prior month but first billable month somehow later) → charge full fee (not first calendar month of service). If `started_on` after billing month end → should not happen for active service; treat as no billable days / review.
- **Why:** Matches the stated formula and examples; keeps tier logic untouched.
- **Alternatives:** Pro-rate from first meal payment date — rejected; product uses subscription start inclusive.

### 6. Store proration + eligibility reason in existing JSON snapshots

- **Choice:** Extend `pricing_snapshot` (and mirror key fields on wallet txn metadata already nested under `pricing_snapshot`) with: `full_monthly_amount`, `subscription_started_on`, `days_in_month`, `remaining_billable_days`, `daily_delivery_fee`, `proration_applied` (bool), and set `failure_reason` / snapshot `eligibility_reason` when skipping for no meal.
- **Why:** Avoids migration; fields already documented as pricing inputs/outputs.
- **Alternatives:** New columns — deferred unless reporting requires indexed filters.

### 7. Query performance

- **Choice:** Add a focused helper `customer_has_successful_meal_in_month(customer, year, month)` using a single exists() query on `OrderDelivery` filtered by subscription__customer, payment_status charged, service_date range for the month in billing TZ. Call once per attempt inside the already-batched worker. For first-time check, one ordered/exists query on `CustomerSubscription` for the customer (count/earliest id), not N+1 across unrelated tables.
- **Why:** Cron already pages subscription ids; avoid loading full delivery histories.

## Risks / Trade-offs

- **[Risk] service_date vs charged_at timezone mismatch** → Mitigation: define eligibility month using `service_date` in Asia/Dhaka (consumption day); document; add tests around month boundaries.
- **[Risk] First-time false positive for legacy migrated subscriptions** → Mitigation: any historical `CustomerSubscription` row counts; if migrations created synthetic history, audit once in implementation notes / optional data fix out of scope.
- **[Risk] Decimal daily division (310/31)** → Mitigation: compute final as `(full_amount * billable_days) / days_in_month` quantized to 0.01 to match money rules and reduce intermediate drift.
- **[Risk] PENDING rows accumulate without meal all month** → Mitigation: acceptable; next month’s billing creates a new month key; unpaid prior month stays unpaid (no back-charge from prior-month meals alone — by design).
- **[Trade-off] Manual override bypasses meal gate** → Ops can still force-charge; automatic path stays fair.

## Migration Plan

1. Deploy code-only change (no schema migration expected).
2. Existing cron schedule unchanged (08:30 / 14:30 / 18:30 Asia/Dhaka wrappers).
3. Rollback: revert deploy; JSON snapshot fields are additive and ignored by old code.
4. No backfill of previously over-charged fees in this change (ops/manual refunds if needed).

## Open Questions

None material for implementation. Minor quantize preference (`(full * days) / month_days` vs `daily * days`) is decided above as the former for stable money math.
