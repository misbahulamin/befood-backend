# Test Meal — Flutter Integration

Customer Test Meal funnel contracts for mobile. Prefer backend `order_window` defaults — never hardcode “tomorrow” or Meal OFF clock times.

## Auth

- Header: `Authorization: Token <token>` (or project JWT equivalent)
- Role: verified customer (`CUSTOMER` group + identity verified)
- Base path: `/api/v1/test-meals/`

## Recommended flow (confirm-first)

1. `GET /eligibility/` — gate CTA + read `order_window` defaults and `navigation_action`
2. If `navigation_action=address_completion` → force address screen for `incomplete_address_order_public_id`
3. If eligible and `navigation_action=order` → `GET /packages/` (preselect `is_default_for_test_meal`)
4. Preselect `order_window.default_service_date` + `default_meal_period`; disable closed periods from `periods[]`
5. Show menu/price preview via published menu + `POST /quote/`
6. `POST /orders/` **without** requiring address (`address_public_id` optional) + `Idempotency-Key`
7. On success: bilingual confirmation → navigate to address add/select for that `public_id`
8. Block home/bottom/back until `POST /orders/{public_id}/address/` succeeds
9. History via `GET /orders/`; cancel via `POST /orders/{public_id}/cancel/` when `can_cancel`

## Endpoints

### Eligibility

`GET /api/v1/test-meals/eligibility/?package_public_id=<uuid>&service_date=YYYY-MM-DD`

```json
{
  "eligible": true,
  "is_active_subscriber": false,
  "quota_limit": 2,
  "quota_used": 1,
  "quota_remaining": 1,
  "reason": null,
  "message_bn": null,
  "message_en": null,
  "currency": "BDT",
  "delivery_windows": {
    "lunch": {"start": "11:00", "end": "14:00"},
    "dinner": {"start": "19:30", "end": "22:30"}
  },
  "order_window": {
    "timezone": "Asia/Dhaka",
    "business_date": "2026-12-17",
    "default_service_date": "2026-12-17",
    "default_meal_period": "dinner",
    "periods": [],
    "is_empty": false,
    "empty_reason_code": null,
    "empty_message_en": null,
    "empty_message_bn": null
  },
  "navigation_action": "order",
  "active_order_public_id": null,
  "address_completion_required": false,
  "incomplete_address_order_public_id": null
}
```

When ineligible, show `message_bn` (required for `QUOTA_EXHAUSTED`). See [meal-order-window-eligibility.md](../backend/meal-order-window-eligibility.md).

### Packages

`GET /api/v1/test-meals/packages/`

```json
[
  {
    "public_id": "…",
    "name": "Student Package",
    "meal_name": "Student Package",
    "is_default_for_test_meal": true
  }
]
```

Default package comes from `OrderWalletSettings.test_meal_default_package` (stable id), not display name.

### Quote

`POST /api/v1/test-meals/quote/`

```json
{
  "service_date": "2026-11-17",
  "meal_period": "lunch",
  "package_public_id": "…"
}
```

Response includes `meal_price`, `box_charge`, `total_price`, delivery window. Quote does **not** create an order.

### Create (address optional)

`POST /api/v1/test-meals/orders/`  
Header: `Idempotency-Key: <uuid>`

```json
{
  "service_date": "2026-11-17",
  "meal_period": "lunch",
  "package_public_id": "…",
  "special_instructions": "Less spicy"
}
```

Omit `address_public_id` to confirm without address. Success: `201` (or `200` with `idempotent_replay: true`).  
Order is `confirmed` + `unpaid` + `manual`. Wallet unchanged. Missing address is **not** a pending status.

### Assign address

`POST /api/v1/test-meals/orders/{public_id}/address/`

```json
{ "address_public_id": "…" }
```

Sets `address_assigned_at`. Idempotent for the same address. Does not change `order_status`.

### Cancel

`POST /api/v1/test-meals/orders/{public_id}/cancel/`

Optional `{ "reason": "…" }`. Allowed only before Lunch/Dinner OFF deadline (`can_cancel` / `cancellation_deadline_at` on list/detail).  
Cancelled orders do **not** count toward lifetime quota (cancel restores remaining capacity).

### History

- `GET /api/v1/test-meals/orders/?page=1&page_size=20`
- `GET /api/v1/test-meals/orders/{public_id}/`

Fields include `address_completion_required`, `address_assigned_at`, `can_cancel`, `cancellation_deadline_at`.

### Funnel / analytics (optional client)

Keep client funnel: `test_meal_started`, `test_meal_submitted`.  
Server owns: `test_meal_order_confirmed`, `test_meal_address_pending`, `test_meal_address_completed`, `test_meal_order_cancelled`.

## Error cheat sheet

| HTTP | `error_code` | UI hint |
|------|--------------|---------|
| 422 | `ACTIVE_SUBSCRIBER` | Hide order CTA |
| 422 | `QUOTA_EXHAUSTED` | Show `message_bn` |
| 422 | `CUTOFF_PASSED` | Refresh eligibility / disable period |
| 422 | `ADDRESS_NOT_FOUND` | Pick another address |
| 409 | `IDEMPOTENCY_CONFLICT` | New key or fix payload |

## Home CTA routing

Use `navigation_action` from eligibility:

| Action | Route |
|--------|-------|
| `address_completion` | Address screen for incomplete order |
| `history` | History (active first) |
| `order` | New order screen |
| `history_quota_exhausted` | History + quota message |
