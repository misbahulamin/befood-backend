# Test Meal Orders (Backend)

Lifetime Test Meal trials for **authenticated non-subscribers**. Orders confirm without wallet debit or online payment (`confirmed` + `unpaid` + `manual`), enforce a lifetime quota of two accepted orders, reuse published slot pricing and the shared Test/Guest **order-window** cutoff (`now >=` Meal OFF deadline, Asia/Dhaka), and create a standalone `OrderDelivery` stop for ops/kitchen/board.

## Quick summary

| Concern | Behavior |
|---------|----------|
| Who | Verified customer with **no** active subscription |
| What | One meal for `service_date` + `meal_period` (`lunch` \| `dinner`) + package |
| Price | Published slot `final_meal_price_snapshot` + `OrderWalletSettings.test_meal_box_price` |
| Pay | Manual admin recording only in v1 (no wallet debit, no gateway) |
| Quota | Count of non-cancelled `TestMealOrder` rows per customer (`failed` still counts; `cancelled` does not) |
| Limit default | `test_meal_lifetime_quota = 2`, box default `10.00` |
| Fulfillment | Dedicated `OrderDelivery` with `test_meal_order` set; `order`/`subscription` null |
| Delivery charge | Mark-delivered syncs Test Meal status **without** `charge_delivered_meal` |

## Settings

Admin: `GET/PATCH /api/v1/web/orders/order-wallet-settings/`

| Field | Default | Notes |
|-------|---------|-------|
| `test_meal_box_price` | `10.00` | Snapshotted on each Test Meal order |
| `test_meal_lifetime_quota` | `2` | Accepted-order lifetime cap |
| `test_meal_default_package` | `null` | Stable FK to `MealCategory`; packages API marks `is_default_for_test_meal` (not display-name match) |

## Models

- `TestMealOrder` (`PublicIdMixin`): package, customer, service slot, price snapshots, address snapshots, delivery windows, `order_status`, `payment_status`, payment fields, idempotency key.
- `TestMealPaymentEvent`: audit for record/correct/refund.
- `TestMealFunnelEvent`: deduped CTA instrumentation (`event_name` + `client_event_id` + customer or correlation).
- `OrderDelivery.test_meal_order`: nullable FK; parent exclusivity for new rows is exactly one of (`order`, `subscription`, `test_meal_order`).

### Order status transitions

`confirmed` → `preparing` → `out_for_delivery` → `delivered`  
Also: `confirmed`/`preparing`/`out_for_delivery` → `cancelled` or `failed` (terminal).

Payment statuses (`unpaid` \| `paid` \| `refunded`) are independent of fulfillment.

## Customer APIs

Base: `/api/v1/test-meals/`  
Auth: verified customer. Scope is always the authenticated customer.

| Method | Path | Side effects |
|--------|------|----------------|
| `GET` | `/eligibility/` | None (includes `order_window` + navigation hints) |
| `GET` | `/packages/` | None (`is_default_for_test_meal` flag) |
| `POST` | `/quote/` | None |
| `POST` | `/orders/` | Create confirmed order + delivery stop (address optional) |
| `GET` | `/orders/` | Paginated history |
| `GET` | `/orders/{public_id}/` | Detail |
| `POST` | `/orders/{public_id}/address/` | Assign delivery address (idempotent) |
| `POST` | `/orders/{public_id}/cancel/` | Customer cancel before order-window deadline |
| `POST` | `/funnel-events/` | Optional instrumentation |

See also [meal-order-window-eligibility.md](./meal-order-window-eligibility.md).

### Eligibility extras

`GET /eligibility/` also returns:

| Field | Meaning |
|-------|---------|
| `order_window` | Shared default date/period + Lunch/Dinner open flags + deadlines |
| `navigation_action` | `address_completion` \| `history` \| `order` \| `history_quota_exhausted` |
| `address_completion_required` | True when an active order still lacks address |
| `incomplete_address_order_public_id` | Order to resume for address completion |
| `active_order_public_id` | Active (non-terminal) order when present |

Optional query: `package_public_id`, `service_date` (YYYY-MM-DD).

### Create body

```json
{
  "service_date": "2026-11-17",
  "meal_period": "lunch",
  "package_public_id": "<uuid>",
  "address_public_id": "<uuid>",
  "special_instructions": "Less spicy"
}
```

`address_public_id` is **optional**. Omit it to confirm without address (`order_status=confirmed`, `address=null`). Then call assign-address.

Optional header: `Idempotency-Key`

- Same key + same payload → `200` replay (`idempotent_replay: true`)
- Same key + different payload → `409` `IDEMPOTENCY_CONFLICT`

### Assign address

`POST /orders/{public_id}/address/`

```json
{ "address_public_id": "<uuid>" }
```

- Snapshots address onto `TestMealOrder` + linked `OrderDelivery`
- Sets `address_assigned_at`
- Idempotent when the same address is re-submitted
- Does not change `order_status`

### Customer cancel

`POST /orders/{public_id}/cancel/`

Optional body: `{ "reason": "..." }`

| Rule | Behavior |
|------|----------|
| Window | Allowed only while `now <` Lunch/Dinner OFF deadline for the order’s service date/period (rejects when `now >= deadline`) |
| Status | Cancellable while `confirmed` / `preparing` (non-cancellable: delivered/cancelled/failed/out_for_delivery per service rules) |
| Quota | Cancelled orders do **not** count toward lifetime quota (cancel restores remaining capacity) |
| Kitchen | Linked scheduled delivery is skipped |

List/detail include `can_cancel` and `cancellation_deadline_at` for UI.

### Pricing

```
total = meal_price + box_charge
```

Snapshots: `meal_price`, `box_charge`, `total_price`, `currency=BDT`.

Delivery windows (Asia/Dhaka local) come from the active `Lunch` and `Dinner` entries in the admin's delivery schedule
(`delivery_schedules`). Without an active entry, lunch is `11:00`–`14:00` and dinner `19:30`–`22:30`. An order keeps
the window it was created with.

### Eligibility reasons

| Code | Meaning |
|------|---------|
| `ACTIVE_SUBSCRIBER` | Has active subscription |
| `QUOTA_EXHAUSTED` | Lifetime non-cancelled orders ≥ quota (Bengali message required) |

Unauthenticated callers receive `401`.

## Admin APIs

Base: `/api/v1/web/orders/test-meals/`  
Auth: verified admin.

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/orders/` | List/search/filter |
| `GET` | `/orders/{public_id}/` | Detail |
| `POST` | `/orders/{public_id}/record-payment/` | Record or correct payment |
| `GET` | `/analytics/` | KPIs + chart series |

List filters: `service_date`, `date_from`/`date_to`, `meal_period`, `order_status`, `payment_status`, `package_public_id`, `zone_public_id`, `search`/`q`, `converted`.

### Revenue split (analytics)

| Field | Definition |
|-------|------------|
| `confirmed_order_value` | Sum of order totals in range |
| `collected_revenue` | Sum of `amount_collected` for paid orders |
| `outstanding_amount` | Sum of unpaid order totals |
| `delivered_unpaid_order_count` | Delivered + unpaid |

Primary conversion rate = after-delivery first subscribe customers / delivered Test Meal customers × 100 (0 when denominator is empty).

## Ops integration

- `meal_demand.get_demand` / kitchen requirement: additive `test_meal_count` (cancelled/failed excluded).
- Deliveryman board / today summary: `test_meal_quantity`; `total = regular + guest + test`.
- Admin dashboard: `test_meals_served` and consolidated total = regular + guest + test.
- Guest Meal and subscription wallet charge paths are unchanged.

## Error map

| HTTP | Typical codes |
|------|----------------|
| `401` | Unauthenticated |
| `403` | Not verified customer/admin |
| `404` | Other customer's order (customer detail) |
| `409` | `IDEMPOTENCY_CONFLICT` |
| `422` | `ACTIVE_SUBSCRIBER`, `QUOTA_EXHAUSTED`, `INVALID_DATE`, `CUTOFF_PASSED`, `PRICE_UNAVAILABLE`, `ADDRESS_NOT_FOUND`, … |

Body shape: `{ "detail": "...", "error_code": "..." }`.

## How to verify

```bash
python manage.py test orders.tests.test_test_meal
python manage.py test orders.tests.test_guest_meal orders.tests.test_meal_demand delivery_zones.tests.test_zone_based_delivery
```
