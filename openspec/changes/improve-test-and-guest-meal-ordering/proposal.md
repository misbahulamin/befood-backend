# Proposal

## Why

Test Meal and Guest Meal ordering currently pick the wrong default service date (mobile hardcodes “tomorrow” in Asia/Dhaka), require a delivery address before Test Meal confirmation, and lack customer cancellation against Admin Meal ON/OFF deadlines. Customers cannot reliably order the still-open meal period for today, and ops/kitchen must not be blocked by address completion.

## What Changes

- Add a **backend-authoritative shared meal-order window eligibility** API/service (Asia/Dhaka via `MealOffSettings`) used by both Test Meal and Guest Meal for default date, Lunch/Dinner active/disabled state, published-menu gates, and live refresh after deadline expiry.
- Fix mobile default date/period selection so “today” remains selected while at least one meal period is still orderable; disable only closed periods; advance to the next published orderable date only when both periods are closed.
- Add Test Meal **menu + price preview** (reuse published monthly menu + existing quote/pricing; mirror Guest Meal preview UX) with **Student package as default** when active/available (stable identifier, not display name).
- Change Test Meal confirm flow to **confirm order immediately without address**, keep normal `confirmed` status and kitchen/ops visibility, then **force address add/select as a customer-app navigation requirement** (not an order-status gate). Support assign-address-by-order-id, restart resume, idempotent confirm, and dispatch-time address checks only.
- Add **customer cancellation** for Test Meal and Guest Meal before the matching Lunch/Dinner OFF deadline; enforce again on backend; apply existing payment/refund/quota/kitchen/demand rules without duplicate financial side effects.
- Add **smart Test Meal home navigation** (active order → history or address completion; quota remaining after delivered → order screen; quota exhausted → history + limit message).
- Extend Admin Test/Guest Meal views with address-added / not-added metadata, cancellation/refund fields where missing — **without** treating missing address as pending fulfillment.
- Extend analytics catalog/events so confirmation, address completion, cancellation, quota, and history are tracked separately (reuse existing catalog names where equivalent).
- Cross-repo work: backend (`befood-backend`), Flutter (`befood_mobile`), Admin (`befood-frontend`). No duplicate Meal ON/OFF deadline settings; no mock/hardcoded deadlines.

## Capabilities

### New Capabilities

- `meal-order-window-eligibility`: Shared backend eligibility for orderable service dates and meal periods (deadlines, published menu, default selection hints) for Test Meal and Guest Meal.
- `test-meal-order-experience`: Test Meal confirm-without-address, post-confirm address completion navigation, menu/price preview, default Student package, smart home navigation, and customer cancellation.
- `guest-meal-customer-cancellation`: Customer Guest Meal cancel before Meal OFF deadline with refund/quota/demand updates in one safe transaction.
- `test-meal-ops-address-visibility`: Admin Test/Guest Meal surfaces show address completion and cancellation metadata without changing order status semantics.
- `test-guest-meal-activity-analytics`: Analytics events for Test/Guest Meal order, address, cancel, quota, and history flows.

### Modified Capabilities

- `meal-off-deadline-settings`: Document same-day cutoff alignment already used in code, and that the same Lunch/Dinner OFF times gate Test/Guest Meal **ordering and cancellation** (no second deadline store).
- `subscription-meal-cutoff-eligibility`: Clarify interaction only — Test/Guest order/cancel closed-at-or-after semantics must not silently rewrite subscription meal-off `is_past_meal_cutoff` without an explicit shared helper contract (see design).

## Impact

- **Backend:** `orders/services/meal_off.py`, new shared eligibility service, `orders/services/test_meal.py`, `orders/services/guest_meal.py`, Test/Guest customer + admin APIs/serializers, models (nullable address already exists; address-assigned-at / cancelled-by fields as needed), kitchen/dispatch address checks, analytics catalog + emit, tests/docs.
- **Mobile:** `lib/test_meal/**`, `lib/guest_meal/**`, home CTA routing, localization (en/bn), analytics instrumentation; remove tomorrow-hardcoded defaults.
- **Admin frontend:** Test/Guest meal list/detail columns for address completion + cancellation; settings remain `/admin/settings` Meal ON/OFF (no duplicate deadline UI).
- **Non-goals:** Do not reinvent pricing, wallet formulas, published menu, subscription lifecycle, Instant Meal, or invent new quota restore rules beyond existing Test Meal lifetime accounting.
