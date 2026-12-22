# Tasks

## 1. Admin Test Meal cancel

- [x] 1.1 Add `cancel_admin_test_meal_order` (or equivalent) in `orders/services/test_meal.py` reusing status/cutoff/`transition_test_meal_order_status`/analytics patterns from customer cancel, and verify a focused service/API unit test covers success + `ORDER_NOT_CANCELLABLE` + `CUTOFF_PASSED`
- [x] 1.2 Add optional-reason serializer + `AdminTestMealCancelView` (`IsVerifiedAdmin`) returning admin detail payload, and verify OpenAPI/schema annotations are present like sibling admin Test Meal views
- [x] 1.3 Register `test-meals/orders/<uuid:public_id>/cancel/` in `orders/api/web_urls.py` before the detail route, and verify Django resolves the path (no 404) for POST while customer cancel path still works
- [x] 1.4 Document admin cancel in `orders/docs/frontend/admin-test-meals.md` (path, body, error codes) and verify the documented URL matches the registered route name/path

## 2. Meal orders daily summary

- [x] 2.1 Implement `resolve_ops_meal_period_for_summary` (period-None → today’s lunch; otherwise use `get_current_delivery_period`) with `meal_period_ends_at`, and verify unit tests cover pre-lunch, lunch window, and dinner window cases
- [x] 2.2 Implement count aggregation for Test Meal (exclude cancelled/failed) and Guest Meal (exclude cancelled) as order counts for date+period, and verify zero and non-zero fixtures return the expected integers
- [x] 2.3 Add verified-admin GET view + serializer for `meal-orders-daily-summary/` (include `cancelled_orders_excluded: true`), register it in `web_urls.py`, and verify API tests assert `200` + required fields for admin and `401`/`403` for non-admin
- [x] 2.4 Document the summary contract in `orders/docs/frontend/admin-test-meals.md` (or a short sibling ops note) matching frontend field names, and verify docs list `date`, `current_meal_period`, counts, and optional `meal_period_ends_at`

## 3. Integration verification

- [x] 3.1 Run the new/updated Test Meal + summary test modules and verify they pass locally
- [x] 3.2 Smoke-check against a running server: admin cancel no longer 404s; daily summary returns `0`/`0` when empty; confirm admin sidebar can show badges once frontend refetches
