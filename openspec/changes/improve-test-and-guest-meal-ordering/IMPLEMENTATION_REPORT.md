# Implementation Report — improve-test-and-guest-meal-ordering

## Status

All tracked tasks **1.x–7.x** are complete across backend (`befood-backend`), mobile (`befood_mobile`), and admin frontend (`befood-frontend`).

## Features done

| Area | What shipped |
|------|----------------|
| Order window | `orders/services/meal_order_window.py` — `is_order_window_closed` (`now >= deadline`), defaults, bilingual period reasons; subscription `is_past_meal_cutoff` unchanged |
| Eligibility APIs | Test Meal `GET /eligibility/` + Guest Meal `GET /usage/` nest `order_window`; Test Meal also returns navigation hints |
| Confirm without address | Optional `address_public_id` on create; confirmed status; fulfillment stop with empty snapshots |
| Assign address | `POST /test-meals/orders/{id}/address/`; `address_assigned_at`; idempotent |
| Dispatch gate | Out-for-delivery validates address presence without cancelling; kitchen does not exclude null-address confirmed Test Meals |
| Customer cancel | Test Meal + Guest Meal cancel endpoints; Guest refund idempotent; Test Meal quota not restored |
| Default package | `OrderWalletSettings.test_meal_default_package` → packages `is_default_for_test_meal` |
| Admin fields | `address_added`, timestamps, cancel/refund metadata without remapping status |
| Analytics | Catalog + emit: confirm, address pending/completed, cancel, guest refund |
| Mobile UX | Backend eligibility defaults + deadline timers; menu/quote preview; confirm-first + address gate; Home CTA navigation hints; cancel UI; client funnel/analytics |
| Admin UI | Address Added/Not Added + timestamps; cancel/refund fields on Test/Guest pages; Meal OFF settings copy clarifies Test/Guest order+cancel use |
| Docs | `meal-order-window-eligibility.md`; updated Test/Guest backend + frontend docs; analytics event-catalog |

## Key files

### Backend
- `orders/services/meal_order_window.py`
- `orders/services/test_meal.py`, `orders/services/guest_meal.py`
- `orders/api/test_meal_*.py`, `orders/api/guest_meal_*.py`
- `orders/migrations/0030_test_meal_guest_meal_address_cancel.py`
- `orders/tests/test_meal_order_window.py`, `test_test_meal.py`, `test_guest_meal.py`
- `analytics/catalog.py`, `analytics/services/emit.py`

### Mobile (`befood_mobile`)
- `lib/test_meal/**`, `lib/guest_meal/**` (order/history cubits, detail cancel UI, address gate, funnel)
- `lib/home/presentation/home_page.dart` (smart Test Meal CTA routing)
- `l10n.yaml` (repaired truncated file so `flutter gen-l10n` works)

### Admin (`befood-frontend`)
- `src/features/admin/types/adminTestMealTypes.ts`, `adminGuestMealTypes.ts`
- `AdminTestMealsOrdersPage.tsx`, `AdminTestMealDetailPage.tsx`
- `AdminGuestMealsPage.tsx`, `AdminGuestMealDetailPage.tsx`
- `AdminSettingsPage.tsx` (Meal OFF copy)

## Business-logic notes

- Test/Guest order+cancel closed-at-or-after: `now >= deadline`.
- Subscription meal-off remains `now > deadline`.
- Test Meal cancelled rows still consume lifetime quota.
- Guest Meal cancel refunds wallet once (`REFUND`, idempotent key).
- Missing Test Meal address is not an order-status gate.

## Tests (verified)

### Backend
- `orders.tests.test_meal_order_window` — 9/9 OK.
- Focused API tests OK:
  - `test_create_without_address_and_navigation_hint`
  - `test_assign_address_idempotent_and_conflict`
  - `test_customer_cancel_before_deadline_keeps_quota`
  - `test_kitchen_includes_null_address_and_dispatch_requires_address`
  - `test_customer_cancel_refunds_wallet_idempotently`

### Mobile
- `dart analyze lib/test_meal lib/guest_meal lib/home/presentation/home_page.dart` — no errors (info-only hints).
- `flutter test test/test_meal test/guest_meal test/home/presentation/home_greeting_test_meal_cta_test.dart` — **99/99 passed**.

### Admin
- Types + list/detail UI updated to mirror serializer fields; Meal OFF remains the single deadline settings surface.

## Unverified / residual

- Full manual kitchen/dispatch board walkthrough beyond unit/API tests (automated coverage accepted for 7.1).
- Admin React component/Story assertions for address badge copy were verified by type+UI wiring rather than new dedicated Storybook stories.

## Next steps

1. Review cross-repo diffs in `befood_mobile` and `befood-frontend`.
2. Archive with `/opsx-archive` when acceptance is signed off.
