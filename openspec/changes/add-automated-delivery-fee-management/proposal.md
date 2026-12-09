# Proposal

## Why

BeFood already supports manual monthly delivery-fee wallet deduction and a quote-time fee calculator, but admins still collect fees by hand, amounts/tiers are hardcoded, customers cannot choose per-meal vs monthly billing, and there is no automated billing window, retry, or snapshot audit. Completing a production dual-method delivery-fee system removes recurring admin labor while keeping wallet, subscription, and meal-payment invariants intact.

## What Changes

- Add admin-configurable **Delivery Fee Configuration** (enable/disable methods, per-meal amount, monthly lunch/dinner amounts, Both pricing tiers by sub-location active-subscriber count, billing window, min wallet balance, retry policy, timezone).
- Persist a **subscription-bound delivery fee method** (`per_meal` | `monthly`) with configuration snapshot at subscribe/modify time; expose estimate APIs for mobile/admin.
- **BREAKING (pricing rule):** Monthly **Both** fee calculation switches from subscription **quantity** bands to **sub-location active-subscriber count** bands driven by admin tiers (quantity remains meal serving count only).
- Automate monthly delivery-fee billing inside the configured window via existing managed-cron architecture (batched, idempotent, lock-safe); extend `DeliveryFeePayment` for pending/failed/skipped/requires_review lifecycle.
- Enforce wallet eligibility: configured minimum balance **and** residual balance ≥ next scheduled meal price after fee deduction; never allow negative wallet.
- After successful wallet recharge, schedule/retry eligible pending monthly billings (~10 minutes) without duplicate debits or duplicate notifications.
- Attach **per-meal delivery fee** only for customers on the per-meal method during existing meal-delivery wallet charge (idempotent; clear wallet history separation from meal price and monthly fee).
- Enhance Admin Settings, Delivery Zones, and Customer Detail → Delivery Fee tab (context, status reasons, history, billing preview, authorized manual override using the same billing service).
- Update Admin Panel and Mobile subscription confirmation to select fee method with backend-priced amounts (no hardcoded fees).
- Keep legacy subscriptions **without** a stored fee method out of automatic charging until admin/customer assigns a method (no silent default).

## Capabilities

### New Capabilities

- `delivery-fee-configuration`: Global admin settings for methods, amounts, tiers, billing schedule, retry, and validation rules.
- `subscription-delivery-fee-method`: Subscribe/quote/estimate flows that persist fee method + snapshots and expose available methods.
- `per-meal-delivery-fee-charging`: Add per-meal fee to eligible meal-delivery wallet charges with idempotency and accounting clarity.
- `monthly-delivery-fee-automation`: Billing eligibility, subscriber-count pricing, batch cron job, status machine, snapshots, and duplicate protection.
- `delivery-fee-billing-retry`: Recharge-triggered and scheduled retries for pending monthly billings within overdue policy.
- `admin-delivery-fee-management`: Admin APIs/UI contracts for settings, zones fee context, customer delivery tab, preview, and manual override.
- `mobile-delivery-fee-subscription`: Mobile subscription confirmation contracts for method selection and fee display.
- `delivery-fee-notifications`: Customer notifications for successful monthly deduction and non-spammy pending/retry messaging (EN default + BN support).

### Modified Capabilities

- `customer-wallet`: Wallet history MUST distinguish meal payment, per-meal delivery fee, and monthly delivery fee with clear references.
- `meal-delivery-wallet-payment`: Delivered-meal charge path MUST optionally include per-meal delivery fee when the subscription method is `per_meal`, without double-charging or changing non-fee meal rules.
- `managed-cron-install`: Managed cron installer MUST register the monthly delivery-fee billing job schedule(s).
- `managed-cron-runtime`: Runtime wrappers/logging/flock patterns MUST cover the new billing management command.

## Impact

- **Backend apps:** `wallet` (settings, ledger, billing services, APIs, cron), `orders` (subscribe/quote/modify persistence), `delivery_zones` (subscriber counts / zone ops payloads), `user_management` (admin customer delivery context), `notifications` (FCM/inbox), `scripts/cron`.
- **Admin frontend (`befood-frontend`):** Settings → Delivery Fee Configuration; Delivery Zones fee metrics; Customer Delivery Fee tab; reuse existing delivery-fees hub.
- **Mobile (`befood_mobile`):** Subscription confirmation method selection; wallet history labeling; API DTO updates.
- **Reuse (do not replace):** `debit_wallet` / `charge_delivery_fee`, `DeliveryFeePayment`, existing admin deduct APIs, meal charge-on-deliver, Zone→Location→Sub-location hierarchy, singleton settings pattern, managed cron (not new Celery infra).
- **Risks:** Financial double-charge; incorrect Both-tier pricing vs old quantity rule; legacy subscriptions without method; billing job load; meal-stop / min-balance interactions.
- **OpenSpec home:** Planning lives in `befood-backend`; FE/mobile work is specified here and implemented in sibling repos.
