# Proposal

## Why

The admin frontend already calls `POST /api/v1/web/orders/test-meals/orders/{public_id}/cancel/` and `GET /api/v1/web/orders/meal-orders-daily-summary/`, but the live Django URLconf does not register either route (404). Sidebar Test Meal / Guest Meals badges therefore never receive a successful summary (including `0`), and admin Test Meal cancel cannot complete. Shipping these verified-admin endpoints unblocks the already-implemented admin UI.

## What Changes

- Add verified-admin Test Meal cancel: `POST /api/v1/web/orders/test-meals/orders/<uuid:public_id>/cancel/` with optional `reason`, reusing existing cancel transition / quota / analytics behavior (admin actor, not customer ownership).
- Add verified-admin daily summary: `GET /api/v1/web/orders/meal-orders-daily-summary/` returning server `date`, `current_meal_period`, `test_meal_count`, `guest_meal_count`, and optional `meal_period_ends_at` / `cancelled_orders_excluded`.
- Counts are **order counts** for the summary date + current meal period (not Kitchen Today box/cook headcounts); cancelled/failed Test Meals and cancelled Guest Meals are excluded.
- Document the contracts in admin Test Meal / ops-facing backend docs so frontend and OpenAPI stay aligned.
- Add focused API tests covering cancel success/failure and summary zero/non-zero period cases.

## Capabilities

### New Capabilities
- `admin-test-meal-cancellation`: Verified-admin cancellation of Test Meal orders under the web orders admin API.
- `admin-meal-orders-daily-summary`: Lightweight verified-admin daily order-count summary for current meal period (Test Meal + Guest Meal).

### Modified Capabilities
- (none — admin Test Meal list/detail/payment contracts remain unchanged; customer Test Meal cancel under `/api/v1/test-meals/` is unchanged.)

## Impact

- **Backend:** `orders/api/web_urls.py`, `admin_test_meal_views.py` (+ serializers), new/extended service helpers in `orders/services/test_meal.py` (and guest-meal count query), possibly a small shared summary module; tests under `orders/tests/`; docs under `orders/docs/frontend/`.
- **Frontend (already shipped in `befood-frontend`):** No path changes required once these endpoints exist; badges will show `0` when counts are zero because the summary request succeeds.
- **Auth:** `IsVerifiedAdmin` only; customers continue to use existing customer cancel routes.
- **Non-goals:** Guest Meal admin cancel; changing Kitchen Today / meal-demand math; client-side meal-period calculation; altering customer cancel rules beyond reuse of shared transition helpers.
