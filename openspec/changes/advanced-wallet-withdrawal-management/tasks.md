# Tasks

## 1. Data model and withdrawal settings

- [x] 1.1 Add withdrawal method configuration model(s) for `bkash`, `nagad`, and `bank` with enable flag, display name, fixed fee, percent fee, base adjustment, optional min/max, and routing-number-required flag; create migration seeding defaults (enabled, zero fees) and verify `migrate` succeeds
- [x] 1.2 Extend withdraw persistence on `WalletTransaction` (typed fields and/or structured metadata) for payout account details, `withdrawal_charge`, `net_payout_amount`, charge/rule snapshots, and approve-time external reference/admin note; verify migration and model constraints
- [x] 1.3 Add unit tests for settings defaults/validation (no arbitrary formula storage, non-negative fees, decimal places) and verify they pass

## 2. Withdrawable balance and charge services

- [x] 2.1 Confirm/align `compute_maximum_withdrawable` and wallet serializers/OpenAPI with subscription-aware rules (active meal-stop floor vs non-subscriber finalized liability; commission excluded) and add/adjust tests for 700/100 → 600 and unsubscribed full/liability cases
- [x] 2.2 Implement central Decimal withdrawal charge calculator (fixed, percent+base adjustment, combined) with net>0 and min/max enforcement; verify unit tests cover the 400/5/2% → 7.90 and fixed 10.00 examples
- [x] 2.3 Implement account-detail validators per payout method (bKash/Nagad confirm match; bank required fields; routing optional unless configured) and verify validation tests pass

## 3. Customer withdrawal APIs

- [x] 3.1 Add customer `GET` available withdrawal methods endpoint returning only enabled methods and required field descriptors; verify auth and OpenAPI
- [x] 3.2 Add `POST` withdraw charge preview endpoint using the central calculator; verify preview matches calculator tests and rejects disabled methods / invalid nets
- [x] 3.3 Update `POST /wallet/withdraw/` to require method + account details, compute/store charge+net+snapshot, reserve gross amount, expand idempotency fingerprint; verify API tests for success, over-withdrawable, amount-only rejection, and idempotency conflicts
- [x] 3.4 Extend customer wallet transaction list/detail with masked payout summary, charge, net receive, and customer-facing status mapping; verify serializer tests and that full account numbers are absent from customer responses

## 4. Admin config and funding review APIs

- [x] 4.1 Add verified-admin GET/PATCH withdrawal configuration API and wire URLs/OpenAPI; verify permission denials and persistence tests
- [x] 4.2 Extend admin wallet-funding withdraw list/detail with subscription status, balances, method, charge, net payout, and account details; verify admin serializer tests
- [x] 4.3 Update approve to accept external reference/admin note, re-check eligibility, debit Admin Wallet custody by **net payout**, complete without second customer debit; verify approve tests including float shortfall leaving request pending
- [x] 4.4 Confirm reject still releases **gross** reservation, stores reason, skips custody debit, and keeps meal-resume behavior; verify reject tests
- [x] 4.5 Add/adjust Admin Wallet custody and reporting tests so customer_withdraw amount equals net, charge is retained on the customer txn, and charge is not posted as expense/profit automatically

## 5. Notifications and documentation

- [x] 5.1 Update withdraw approve/reject customer push (and inbox if applicable) to banking-style EN/BN copy including gross, net, and available balance; verify notification tests and that send failures do not roll back resolution
- [x] 5.2 Publish/update backend docs under `wallet/docs/backend/` for withdrawal settings, charge rules, and accounting (gross/net/charge); verify docs match implemented endpoints
- [x] 5.3 Publish/update frontend docs under `wallet/docs/frontend/` for admin settings, admin withdraw management, and mobile withdraw/preview/history contracts with request/response examples; verify examples match OpenAPI

## 6. Sibling client contracts (tracked via docs + coordination)

- [x] 6.1 Produce an admin frontend implementation checklist in frontend docs covering Settings Withdrawal Configuration and withdraw management/approve/reject UI against the new APIs; verify checklist items map 1:1 to documented endpoints/fields
- [x] 6.2 Produce a mobile implementation checklist in frontend docs covering redesign (balances, method cards, dynamic fields, preview-driven charge/net, history masking/status mapping); verify checklist items map 1:1 to documented endpoints/fields

## 7. Integration verification

- [x] 7.1 Run focused backend test suites for wallet withdrawable, funding withdraw create/preview/approve/reject, charge calculator, custody, and notifications; verify all pass
- [x] 7.2 Manually or via API integration verify the scenario matrix from the proposal (active 600 max, unsubscribed full/small balance, referral commission unchanged, method fields, fee modes, snapshot immutability, duplicate protection); record results in the backend verification notes or test names
- [x] 7.3 Confirm OpenAPI/schema generation for touched endpoints succeeds and documents new fields/errors without removing required existing recharge contracts

## Workflow follow-up

- After backend apply and sibling UI work are verified, archive this OpenSpec change and sync delta specs into main specs.
- Coordinate `befood-frontend` and `befood_mobile` releases with the breaking withdraw create contract.
