# Proposal

## Why

New customers must currently meet the regular Minimum Recharge Amount (e.g. ৳1000) before they can fund a wallet, which blocks onboarding even though Subscription Minimum is lower (e.g. ৳500). BeFood needs a first successful provider recharge to use the Subscription Minimum as the floor, then revert to the regular Minimum Recharge Amount—both values always taken from Admin Settings, never hardcoded.

## What Changes

- Introduce centralized **effective minimum recharge** resolution: first-time customers (no successful `type=recharge` + `status=completed` history) use `min_wallet_balance_to_order` (Subscription Minimum); returning customers use `minimum_recharge_amount`.
- Enforce that effective minimum in all customer recharge request paths (service-layer validation; Decimal only).
- Expose additive customer wallet fields: `is_first_time_recharge` and `effective_minimum_recharge_amount` (keep existing `minimum_recharge_amount` as the admin regular threshold for compatibility).
- Exclude referral commission, cashback/adjustment credits, refunds, and non-recharge credits from first-time status.
- Pending / failed / cancelled (rejected) recharges MUST NOT end first-time eligibility; only the first successful completed recharge does.
- Prevent concurrent/duplicate abuse so the first-time floor cannot be used for multiple successful completions.
- Update customer web (`befood-frontend`) and Flutter (`befood_mobile`) recharge UX to show the effective minimum, bilingual first-time info copy, and client validation against the effective amount.
- Add regression tests for first-time, returning, rejected/pending, concurrent, and dynamic admin thresholds.
- No change to existing wallet balances, ledger history rewrite, subscription, meal-block, referral payout amounts, or admin threshold storage schema (reuse existing settings fields).

## Capabilities

### New Capabilities
- `first-time-minimum-recharge`: eligibility, effective-minimum derivation from Admin Settings, concurrency safeguards, and client-facing first-time messaging contract.

### Modified Capabilities
- `wallet-funding`: recharge request validation MUST use the customer-effective minimum instead of only the global regular minimum.
- `customer-wallet`: wallet summary MUST expose first-time status and effective minimum recharge amount for clients.

## Impact

- **Backend (`befood-backend`)**: `wallet/services/funding.py` (central validation), wallet serializers/views/OpenAPI, tests under `wallet/tests/`; reads `OrderWalletSettings.min_wallet_balance_to_order` + `minimum_recharge_amount` via existing settings service. Prefer history-derived eligibility (no required new DB column); optional denormalized flag only if needed for locking—default is computed.
- **Admin Settings**: no new threshold fields; existing Subscription Minimum and Minimum Recharge Amount remain authoritative.
- **Frontend**: `F:\befood\Software\befood-frontend` wallet recharge form/stepper + amount validation/i18n.
- **Mobile**: `F:\befood\Software\befood_mobile` wallet DTOs/models + recharge amount step + i18n.
- **Related in-flight change**: builds on `minimum-recharge-amount` (already implemented in code); does not replace admin storage of the regular minimum.
- **Compatibility**: additive API fields; old clients that only read `minimum_recharge_amount` still see the regular floor until updated—web/mobile updates in this change are required for correct first-time UX.
- **Data safety**: no rewrite of historical transactions; no change to non-recharge credit paths.
