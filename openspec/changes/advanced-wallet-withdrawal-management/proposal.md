# Proposal

## Why

Customer withdrawals today only accept an amount, always store `method=manual`, and expose no payout destination or fee breakdown—so admins cannot see where to send money, and customers cannot preview charges or net receive amounts. Unsubscribed customers should already withdraw without the meal-stop floor (backend helper exists), but clients, docs, and the withdraw UX still behave like a single hardcoded threshold flow and need a professional, configurable payout experience.

## What Changes

- Formalize **subscription-aware withdrawable balance**: active subscribers keep `meal_stop_threshold` floor; customers without an active subscription use finalized meal liability only (no meal-stop floor). Commission remains non-withdrawable and must not be double-counted.
- Add **withdrawal payout method selection** (`bkash`, `nagad`, `bank`) with method-specific validated account fields, following the recharge method pattern.
- Add admin-configurable **Withdrawal Configuration** (enable/disable, fixed fee, percentage fee, base adjustment, optional min/max) without executing arbitrary formulas.
- Add a central **withdrawal charge calculation** service plus a **preview API**; create/approve paths must use backend math with `Decimal` (2 dp), never client-side finals.
- Persist per-request **gross amount, charge, net payout, payout method, account details, and charge/rule snapshots** so later config edits cannot mutate historical requests.
- Extend **admin funding withdraw management** to show subscription status, balances, payout destination, charge, net payout, and capture external transfer reference / admin note on approve (manual payout workflow unchanged—no automated bKash/Nagad/Bank APIs).
- Keep **reserve-on-request / release-on-reject / Admin Wallet custody-on-approve** architecture; ensure wallet deduction equals **gross** requested amount (not net), and track charge vs net distinctly in financial records.
- Update **customer-facing history** (masked account, charge, net receive, banking-style status mapping) and **BN/EN push notification** copy for successful/failed withdrawals.
- Publish **frontend/mobile integration contracts** for admin settings, admin withdraw management, and mobile withdraw redesign (sibling repos consume these contracts).
- **BREAKING** (customer withdraw API): `POST /wallet/withdraw/` will require payout method + validated account details (and will apply configured charges). Amount-only clients must update.

## Capabilities

### New Capabilities

- `subscription-aware-withdrawable`: Canonical withdrawable-balance rules by subscription status, liability handling, and client authority of backend-computed amounts.
- `wallet-withdrawal-payout-methods`: Enabled payout methods, dynamic account-field schemas, and validation rules for bKash / Nagad / Bank Transfer destinations.
- `wallet-withdrawal-charges`: Admin charge configuration, safe fixed/percentage/combined calculation, preview contract, and immutable per-request snapshots.
- `wallet-withdrawal-notifications`: Professional banking-style customer push (and related inbox) copy for successful and failed withdrawals, with BN/EN localization.
- `wallet-withdrawal-admin-frontend`: Admin Settings “Withdrawal Configuration” section and withdraw-request management UI contracts for `befood-frontend`.
- `wallet-withdrawal-mobile-frontend`: Mobile withdraw screen redesign and history/detail contracts for `befood_mobile`.

### Modified Capabilities

- `wallet-funding`: Customer withdraw create/list/detail/approve/reject contracts gain payout method, account details, charge/net fields, snapshots, and eligibility re-checks while preserving pending reservation workflow and idempotency.
- `customer-wallet`: Wallet transaction history/detail expose withdraw payout summary fields (masked destination, charge, net, customer-facing status mapping) without leaking full sensitive account data.
- `admin-wallet-funding-custody`: Customer-withdraw custody and financial tracking distinguish gross wallet deduction, net external payout, and withdrawal charge (charge is not blindly treated as profit).

## Impact

- **Backend (`befood-backend`)**: `wallet` models/services/serializers/views/OpenAPI/tests; likely related settings models or config store; `admin_wallet` custody/reporting; funding notifications; docs under `wallet/docs/`.
- **APIs**: Extend existing `/wallet/`, `/wallet/withdraw/`, `/wallet/transactions/`, and `/api/v1/web/wallet-funding/` rather than duplicating parallel withdraw stacks; add withdraw-methods, charge-preview, and admin withdrawal-config endpoints as needed.
- **Admin Frontend (`befood-frontend`)**: Settings withdrawal config section; funding withdraw list/detail/approve/reject UI updates (consumed via frontend docs/contracts from this change).
- **Mobile (`befood_mobile`)**: Withdraw screen redesign + history/detail + preview integration (same).
- **Non-goals**: Automated provider payout APIs; changing meal-stop automation itself; making referral commission cash-withdrawable; breaking recharge, meal payment, refund, or dual-bucket ledger invariants.
