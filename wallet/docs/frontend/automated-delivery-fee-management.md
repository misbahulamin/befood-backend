# Automated Delivery Fee Management (Frontend / Mobile contracts)

## Settings (Admin)

`GET/PATCH /api/v1/web/delivery-fees/settings/`

Response includes method flags, amounts, billing window, automation/retry, and `tiers[]`.

`POST /api/v1/web/delivery-fees/settings/tiers/` body:

```json
{
  "min_subscribers": 1,
  "max_subscribers": 2,
  "amount": "400.00",
  "is_active": true,
  "sort_order": 10,
  "code": "both_sub_1_2"
}
```

`POST /api/v1/web/delivery-fees/billing-preview/`:

```json
{ "sub_location_public_id": "<uuid>" }
```

Returns counts, projected collection, per-customer rows — **no wallet debit**.

## Subscribe / quote (Mobile + Admin)

Subscribe body **requires**:

```json
{
  "plan_public_id": "<uuid>",
  "meal_preference": "both",
  "quantity": 1,
  "delivery_fee_method": "monthly"
}
```

Quote response adds `available_methods`, `billing_time_notice`, `subscriber_count`.

Both monthly notice: final fee uses subscriber count at **billing time**.

## Wallet history

`delivery_fee.fee_kind` is `per_meal` or `monthly` (from transaction metadata). Label accordingly (EN/BN).

## Delivery zones

Sub-location payloads include `delivery_fee_metrics` (`active_subscriber_count`, matched tier, projected collection).

## Customer delivery fee tab

`delivery-fee-context` adds `delivery_fee_method`, `next_meal_reserve`, `current_month_status`, `current_month_failure_reason`, richer history fields.
