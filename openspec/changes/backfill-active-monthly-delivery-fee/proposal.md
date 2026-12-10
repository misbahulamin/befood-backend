# Proposal

## Why

Legacy active subscriptions still have a blank `delivery_fee_method`, so the monthly delivery-fee cron never includes them. Ops need a one-shot, production-safe way to assign `monthly` to those active subscribers—and only that field—so automatic billing can pick them up without touching lunch/dinner/both preference, snapshots, wallets, or charging anyone during the assignment.

## What Changes

- Add an explicit **ops management command** (with `--dry-run` / counts) that sets `delivery_fee_method=monthly` on **active** subscriptions whose method is blank/null/empty.
- Document the production runbook: dry-run on AWS first, then apply write; verify counts; no other columns updated.
- Clarify that this is **intentional ops assignment**, not silent auto-guess during the billing cron (billing rules stay unchanged).
- **No** wallet debits, **no** fee snapshot rewrites, **no** meal preference changes, **no** overwrite of existing `per_meal` or already-`monthly` rows (assumption: only blank legacy methods).

## Capabilities

### New Capabilities

- `legacy-monthly-delivery-fee-assignment`: Explicit, auditable assignment of `delivery_fee_method=monthly` to active legacy (blank-method) subscriptions via a dry-run-capable ops command; forbids unrelated field mutation and silent billing-time guessing.

### Modified Capabilities

- (none — main `openspec/specs/` does not yet own the archived delivery-fee method requirements; this change introduces the assignment capability as a durable ops behavior.)

## Impact

- `orders` (or `wallet`) management command + thin service helper; unit tests for filter scope and immutability of other fields.
- Production AWS DB: ops runs the command after deploy (propose/apply do **not** connect to production).
- Existing cron / `process_monthly_delivery_fee_billing` unchanged: after assignment, blank→monthly actives become eligible; pricing still uses existing `meal_period_snapshot` (`lunch` | `dinner` | `both`), which was already persisted at subscribe time for legacy customers.
- Customers already on `per_meal` remain unchanged under the default scope.
