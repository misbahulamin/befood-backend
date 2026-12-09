# Automated Delivery Fee Management (Backend)

## Quick summary

Dual-method delivery fees (`per_meal` | `monthly`) with admin configuration, subscriber-count Both tiers, automated monthly billing (managed cron), recharge retry, and per-meal fee on delivered meals.

| Area | Path | Auth |
|------|------|------|
| Settings GET/PATCH | `/api/v1/web/delivery-fees/settings/` | Verified admin |
| Tiers list/create | `/api/v1/web/delivery-fees/settings/tiers/` | Verified admin |
| Tier patch/delete | `/api/v1/web/delivery-fees/settings/tiers/{id}/` | Verified admin |
| Billing preview | `POST /api/v1/web/delivery-fees/billing-preview/` | Verified admin |
| Customer fee context | `GET .../admin/customers/{id}/delivery-fee-context/` | Verified admin |
| Manual deduct | `POST .../admin/customers/{id}/delivery-fee-payments/` | Verified admin |
| Subscribe quote | `POST /api/v1/subscriptions/quote/` | Verified customer |
| Subscribe | `POST /api/v1/subscriptions/` | Verified customer (+ `delivery_fee_method`) |

## Key models

- `DeliveryFeeSettings` (singleton `pk=1`)
- `DeliveryFeePricingTier` (Both bands by subscriber count)
- `CustomerSubscription.delivery_fee_method` + fee snapshots (blank = legacy, never auto-billed)
- `DeliveryFeePayment` statuses: `pending|processing|paid|failed|skipped|requires_review|reversed`

## Business rules

1. New subscribe requires an **enabled** `delivery_fee_method`.
2. Monthly Both price = admin tier for **distinct active subscribers** in the customer’s sub-location (not quantity).
3. Auto monthly billing only when `automation_enabled` and inside billing window (default days 5–15 Asia/Dhaka), unless retrying with `next_retry_at`.
4. Before monthly debit: `balance >= min_wallet_balance_for_fee` and `balance - fee >= next meal price`.
5. Per-meal fee is a separate `delivery_fee_payment` wallet debit keyed by `per-meal-delivery-fee:{delivery.public_id}`.
6. Manual admin deduct uses the same billing service (duplicate paid month rejected).

## Cron

- Command: `python manage.py process_monthly_delivery_fee_billing`
- Wrapper: `scripts/cron/run_monthly_delivery_fee_billing.sh`
- Schedules (UTC): `02:30`, `08:30`, `12:30` (= 08:30 / 14:30 / 18:30 Asia/Dhaka)

## Verify

```bash
python manage.py test wallet.tests.test_delivery_fee_settings wallet.tests.test_delivery_fee
python manage.py process_monthly_delivery_fee_billing --batch-size 10
```
