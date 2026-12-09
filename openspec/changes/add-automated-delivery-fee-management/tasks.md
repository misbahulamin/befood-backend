# Tasks

## 1. Backend settings, models, and pricing engine

- [x] 1.1 Add `DeliveryFeeSettings` singleton and `DeliveryFeePricingTier` models with migrations, admin registration, and seed defaults (per-meal amount, lunch/dinner monthly fees, Both tiers 1–2/400, 3–4/350, 5+/300, window 5–15, min balance 400, timezone Asia/Dhaka, automation off) and verify migrations apply on a clean DB
- [x] 1.2 Implement settings/tier validation (non-overlapping active ranges, valid billing window, positive amounts) with unit tests covering overlap and invalid window rejection
- [x] 1.3 Replace quantity-based Both calculator with subscriber-count pricing engine that reads settings/tiers, counts distinct active eligible subscribers per sub-location, and snapshots rule codes; verify lunch/dinner/Both tier selection tests pass
- [x] 1.4 Extend `DeliveryFeePayment` statuses (`pending`, `processing`, `paid`, `failed`, `skipped`, `requires_review`, `reversed`) plus retry fields (`failure_reason`, `next_retry_at`, snapshot JSON) with migration and uniqueness for paid month; verify existing paid rows remain valid

## 2. Subscription method persistence and estimate APIs

- [x] 2.1 Add nullable `delivery_fee_method` and fee snapshot fields on `CustomerSubscription`; leave legacy rows blank; verify migration and model constraints
- [x] 2.2 Update subscribe/quote/modify serializers and services to require an enabled method for new subscriptions, persist snapshots, and reject disabled methods; verify API tests for per_meal/monthly/disabled/legacy blank
- [x] 2.3 Expose customer estimate/available-methods endpoint(s) returning backend-priced options and Both billing-time notice; verify OpenAPI schema and response contract tests
- [x] 2.4 Document subscription fee-method contract under `orders/docs` or `wallet/docs` and verify examples match the running serializers

## 3. Per-meal charging and wallet history

- [x] 3.1 Integrate idempotent per-meal fee debit into delivered-meal charge path for `per_meal` subscriptions only, keeping meal debit equal to slot final price; verify lunch/dinner/both and monthly-exclusion tests
- [x] 3.2 Ensure wallet serializers distinguish meal payment, per-meal fee, and monthly fee contexts; verify customer wallet list/detail tests
- [x] 3.3 Confirm meal-stop / min-balance evaluation still runs after fee debits without regressing existing meal-payment tests

## 4. Monthly automation, retry, and cron

- [x] 4.1 Refactor shared billing service (eligibility, next-meal residual check, lock, debit via ledger, snapshot record) used by automatic and manual paths; verify insufficient residual, duplicate paid month, missing method/sub-location → requires_review tests
- [x] 4.2 Implement batched management command `process_monthly_delivery_fee_billing` with skip_locked processing and window gating; verify idempotent double-run tests create at most one paid debit
- [x] 4.3 On recharge approval success, set pending billings’ `next_retry_at` to now + configured delay and rely on billing cron (or existing deferred hook if present) for retry; verify recharge-then-retry pays once without duplicate notification
- [x] 4.4 Add `run_monthly_delivery_fee_billing.sh`, update `install_managed_cron.sh` UTC schedules (08:30/14:30/18:30 Asia/Dhaka), and verify installer idempotency / wrapper flock+logging behavior
- [x] 4.5 Extend delivery-fee notifications for monthly success (EN default + BN) with post-commit best-effort send and single-success-notification guard; verify notification tests

## 5. Admin APIs and backend docs

- [x] 5.1 Add verified-admin CRUD APIs for delivery fee settings and Both tiers; verify permission and validation tests
- [x] 5.2 Add read-only billing preview API by sub-location (counts, tier, projected collection, no debit); verify preview does not change wallets
- [x] 5.3 Enrich admin customer delivery-fee context/history with method, status/reason, next-meal reserve, and subscriber-count snapshots; verify admin customer API tests
- [x] 5.4 Expose sub-location fee metrics on delivery-zones admin payloads without duplicating hierarchy; verify zone detail serialization tests
- [x] 5.5 Keep manual deduct as override through shared billing service; verify duplicate paid-month rejection
- [x] 5.6 Update OpenAPI and `wallet/docs/backend` (+ frontend contract docs) for configuration, billing, preview, and override flows; verify documented endpoints match views

## 6. Admin frontend (`befood-frontend`)

- [x] 6.1 Add Settings → Delivery Fee Configuration UI (methods, amounts, tiers CRUD, billing window, automation/retry) wired to admin APIs with client-side validation mirroring backend; verify build and settings smoke path
- [x] 6.2 Add billing preview panel (sub-location select → counts/tier/projection) with no charge side effects; verify UI against preview API
- [x] 6.3 Enhance Delivery Zones sub-location display with subscriber/fee/billing progress fields from API; verify page renders with fixture/mock or staging data
- [x] 6.4 Enhance Customer Detail → Delivery Fee tab (method, status reasons, history, next-meal reserve, manual override using shared API); verify panel flows against backend contract
- [x] 6.5 Update admin subscribe/quote UI if present to send/select fee method from backend estimate; verify no hardcoded fee amounts remain in fee-method UI

## 7. Mobile app (`befood_mobile`)

- [x] 7.1 Add Delivery Fee Method selection cards on subscribe confirm after meal period, driven solely by estimate API; verify Flutter analyze and widget/cubit tests for enabled/disabled methods
- [x] 7.2 Show monthly Both billing-time subscriber-count notice when API provides it; verify copy appears in UI test or golden
- [x] 7.3 Persist and re-fetch selected method via subscribe/detail APIs across restart; verify service/DTO mapping tests
- [x] 7.4 Label wallet history for monthly and per-meal delivery fee types; verify localization covers EN/BN labels

## 8. Cross-platform verification

- [x] 8.1 Run backend delivery-fee, subscription, meal-payment, wallet, and cron-related tests; fix failures before marking complete
- [x] 8.2 Run admin frontend build/relevant tests for settings, zones, and customer delivery fee panels
- [x] 8.3 Run Flutter analyze and subscription/wallet tests for fee-method and history changes
- [x] 8.4 Perform integration checklist: new subscribe per_meal + monthly, automated window charge, residual block, recharge retry once, legacy blank skipped, manual override idempotent, Both tier by subscriber count

## Workflow follow-up

- Archive the change after review and after sibling FE/mobile PRs land or are linked.
- Sync delta specs into main specs during archive/sync workflow.
