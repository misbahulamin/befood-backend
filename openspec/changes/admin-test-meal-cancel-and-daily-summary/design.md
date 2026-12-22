# Design

## Context

See proposal.md for motivation. Frontend (`befood-frontend`) already implements:

- `POST /api/v1/web/orders/test-meals/orders/{id}/cancel/`
- `GET /api/v1/web/orders/meal-orders-daily-summary/`

and hides sidebar badges when the summary request fails (so 404 → no `0` badge).

Observed backend state:

- Admin Test Meal routes in `orders/api/web_urls.py`: list, `record-payment`, detail, analytics — **no** `cancel/`.
- Customer cancel exists: `cancel_customer_test_meal_order` + `POST /api/v1/test-meals/orders/{id}/cancel/` (`IsVerifiedCustomer`, ownership-scoped).
- Shared cancel mechanics: `transition_test_meal_order_status`, `is_order_window_closed`, analytics emit helpers.
- No `meal-orders-daily-summary` route or view.
- `get_current_delivery_period()` can return `(date, None)` before `lunch_off_time`; frontend types require `current_meal_period: 'lunch' | 'dinner'`.

## Goals / Non-Goals

**Goals:**

- Register admin cancel + daily summary under existing `api/v1/web/orders/` mount with `IsVerifiedAdmin`.
- Reuse Test Meal cancel transition / quota / analytics behavior with admin actor semantics.
- Return a frontend-compatible summary payload including explicit `0` counts.
- Keep customer cancel and Kitchen Today contracts unchanged.

**Non-Goals:**

- Admin Guest Meal cancel.
- Changing meal-off settings schema or Kitchen Today serializers.
- Frontend code changes (only verify after backend lands).
- Broad admin Test Meal redesign (payment, analytics, list filters).

## Decisions

### 1. Admin cancel service + view

- **Choice:** Add `cancel_admin_test_meal_order(order_public_id, *, reason='', cancelled_by=None)` (name flexible) that:
  - Locks `TestMealOrder` by `public_id` (no customer filter).
  - Applies the same status gate as customer cancel (`confirmed` / `preparing`).
  - Applies the same cutoff via `is_order_window_closed`.
  - Calls `transition_test_meal_order_status(..., skip_source=ADMIN)` with reason from payload or a short default like `Cancelled by admin`.
  - Emits the existing cancelled analytics event using the order’s customer.
  - Returns admin-serialized detail via `serialize_admin_test_meal_order`.
- **View:** `AdminTestMealCancelView` (POST) next to record-payment; wire in `web_urls.py` **before** the detail `<uuid>/` route (same pattern as `record-payment/`).
- **Errors:** Reuse `_admin_test_meal_error_response` / `TestMealValidationError` codes (`ORDER_NOT_FOUND`, `ORDER_NOT_CANCELLABLE`, `CUTOFF_PASSED`).
- **Alternative considered:** Reuse customer view with admin permission → rejected (ownership + auth class mismatch). Soft-delete-only admin override past cutoff → rejected for v1; keep cutoff parity with customer cancel so ops cannot silently cancel after kitchen lock without an explicit product change later.

### 2. Cancel request body

- **Choice:** Optional `{ "reason": string }` serializer field; trim and store on `cancellation_reason`. Empty body allowed.
- **Why:** Matches frontend ops doc and customer cancel ergonomics.

### 3. Daily summary period selection

- **Choice:** Introduce a small helper (e.g. `resolve_ops_meal_period_for_summary(now=None)`) that always returns `(date, 'lunch'|'dinner', meal_period_ends_at)`:
  1. Start from `get_current_delivery_period`.
  2. If period is `lunch` or `dinner`, use it; set `meal_period_ends_at` to the next transition instant that would change the returned period (for lunch active after lunch_off → dinner_off; for dinner → next calendar day’s lunch_off / end-of-dinner rule as implemented).
  3. If period is `None` (local time ≤ `lunch_off_time`): treat as **upcoming lunch** on that same business `date`, with `meal_period_ends_at = meal_off_deadline(date, lunch)`.
- **Why:** Frontend requires a concrete period; overnight/pre-lunch empty delivery window still needs lunch order badges for today’s lunch ops. Avoid inventing client-side clocks.
- **Alternative considered:** Return `null` period → rejected (breaks typed frontend). Reuse Kitchen Today period fields → rejected (different metric / heavier payload).

### 4. Count aggregation

- **Choice:** Count queryset rows:
  - Test: `TestMealOrder` filtered by `service_date=date`, `meal_period=period`, exclude `order_status` in (`cancelled`, `failed`).
  - Guest: `GuestMealOrder` filtered by the same date/period fields used elsewhere for admin guest list (service_date + meal_period), exclude `status=cancelled`.
- **Response extras:** `cancelled_orders_excluded: true` always for clarity.
- **Metric:** Order count only (Guest `quantity` / boxes intentionally ignored for sidebar badges).
- **Alternative considered:** Sum guest boxes → rejected (frontend ops doc: order counts). Page-walk admin lists → rejected (N+1, pagination caps).

### 5. Module placement

- **Choice:** Prefer a thin `orders/services/meal_orders_daily_summary.py` (or function collocated near meal_off helpers) + view module either new `admin_meal_orders_daily_summary_views.py` or a small addition beside kitchen/settings views in `views.py`. Keep Test Meal cancel in `admin_test_meal_views.py` + `test_meal.py` service.
- **URL:** `path('meal-orders-daily-summary/', ...)` early in `web_urls.py` next to other settings/summary paths.

### 6. Docs + OpenAPI

- **Choice:** Extend `orders/docs/frontend/admin-test-meals.md` with Cancel + Daily summary sections matching the frontend ops note paths/fields. Annotate views with `extend_schema` / `IsVerifiedAdmin` like sibling admin Test Meal views.

## Risks / Trade-offs

- **[Risk] Period-None mapping surprises ops overnight** → Mitigation: document rule in frontend-facing docs; return `meal_period_ends_at` so badges refresh at lunch_off.
- **[Risk] Admin wants force-cancel after cutoff** → Mitigation: out of scope; return `CUTOFF_PASSED`; revisit as separate change.
- **[Risk] Guest date/period field names differ from Test Meal** → Mitigation: confirm GuestMealOrder field names in model before coding; reuse admin guest list filters.
- **[Trade-off] No admin Guest cancel** → Counts still update after Test Meal cancel / natural refetch only.
- **[Risk] Frontend already deployed against 404** → Mitigation: backend deploy alone fixes badges + cancel; no FE release required if paths match.

## Migration Plan

1. Implement service + views + URL registration + tests.
2. Deploy backend; verify Django no longer 404s the two paths.
3. Confirm admin UI: cancel succeeds; sidebar shows `0` when empty and non-zero when orders exist.
4. Rollback: remove the two routes/views; frontend degrades to prior badge-omitted / cancel-404 behavior.

## Open Questions

- None blocking: admin force-cancel after cutoff deferred; period-None → lunch documented above.
