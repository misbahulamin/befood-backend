# First-time Minimum Recharge — Frontend Integration

## Summary

First successful provider recharge may use the **Subscription Minimum** (`min_wallet_balance_to_order`) as the floor. After that, clients must use the regular **Minimum Recharge Amount**. Both values come from Admin Settings (never hardcode 500/1000).

**Target clients:** customer web (`befood-frontend`) and Flutter (`befood_mobile`).

## Wallet summary fields

`GET /wallet/` (additive; old clients ignore unknown fields):

| Field | Type | Meaning |
|-------|------|---------|
| `minimum_recharge_amount` | decimal string | Admin regular floor (unchanged semantics) |
| `is_first_time_recharge` | boolean | No completed `type=recharge` yet |
| `effective_minimum_recharge_amount` | decimal string | Floor to validate/display |

Fallback chain for validation amount: `effective_minimum_recharge_amount` → `minimum_recharge_amount` → safe parse default.

## Client UX rules

1. Validate recharge amount against **effective** minimum.
2. When `is_first_time_recharge` is true, show bilingual info (interpolate API amount):
   - EN: `Get started with a minimum recharge of ৳{amount}.`
   - BN: `মাত্র {amount} টাকা রিচার্জ করে বিফুডের সেবা শুরু করুন।`
3. Returning customers (`is_first_time_recharge=false`): no first-time banner; validate against regular effective minimum.
4. After approval / on next wallet load, refresh wallet so UI flips to the regular floor.

## Recharge below-minimum error

```json
{
  "detail": "Minimum recharge amount is 500.00 BDT.",
  "code": "RECHARGE_BELOW_MINIMUM",
  "minimum_recharge_amount": "500.00"
}
```

`minimum_recharge_amount` here is the **effective** floor for that rejection. Map it into the amount field error.

## Other conflicts (409)

| Code | When |
|------|------|
| `BELOW_REGULAR_RECHARGE_PENDING` | Second below-regular pending while one exists |
| `FIRST_TIME_FLOOR_CONFLICT` | Admin approve of below-regular after another completed recharge (rare race) |

## Manual QA (mobile)

1. New customer: wallet shows `is_first_time_recharge=true`, effective = Subscription Minimum; banner visible.
2. Submit pending at that amount → approve → reload wallet → `is_first_time_recharge=false`, effective = regular; banner gone.
3. Returning customer never sees first-time banner.
