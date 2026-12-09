# Subscription delivery fee method

## Summary

New subscriptions must select `delivery_fee_method` (`per_meal` | `monthly`) when the method is enabled in Delivery Fee Settings. The choice and pricing snapshot are stored on `CustomerSubscription`. Legacy rows with blank method are never auto-billed.

## Subscribe

`POST /api/v1/subscriptions/`

Required field: `delivery_fee_method`.

Disabled methods return field error `DELIVERY_FEE_METHOD_DISABLED`.

## Quote / estimate

`POST /api/v1/subscriptions/quote/`

Optional `delivery_fee_method`. Response includes:

- `available_methods[]` with amounts / error codes
- `billing_time_notice` for monthly Both
- `subscriber_count` when applicable

## Detail serializers

Subscription payloads expose `delivery_fee_method`, `delivery_fee_amount_snapshot`, `delivery_fee_rule_code_snapshot`.
