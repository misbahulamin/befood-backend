# Design

## Context

See `proposal.md` for motivation. Observed baseline from audit:

- **Deadlines:** `MealOffSettings` + `orders/services/meal_off.py` (`meal_off_deadline`, `is_past_meal_cutoff`). Migration `0016_align_meal_off_cutoff_same_day` already uses **same calendar day** for lunch and dinner; main OpenSpec text still said previous-day lunch (corrected in this change’s delta).
- **Cutoff compare today:** `is_past_meal_cutoff` is `now > deadline` (at-or-before still open). Product for Test/Guest order+cancel requires **closed when `now >= deadline`**.
- **Test Meal:** `orders/services/test_meal.py`, APIs under `/api/v1/test-meals/`. Create currently **requires** `address_public_id`; model FK is already nullable. Status starts `confirmed`; fulfillment via `OrderDelivery.test_meal_order`. Lifetime quota counts accepted rows including later cancels. Admin cancel via status transition exists; **no customer cancel endpoint**.
- **Guest Meal:** `orders/services/guest_meal.py`, `/api/v1/guest-meals/` (usage/preview/list-create/detail). Uses `is_past_meal_cutoff` at create. Wallet debit at create. **No customer cancel endpoint.**
- **Mobile bug:** both `lib/test_meal/utils/dhaka_date.dart` and `lib/guest_meal/utils/dhaka_date.dart` default `dhakaTomorrowIso()` — root cause of post-midnight “next day” selection. Guest Meal already has menu preview widgets; Test Meal order steps are `form → address → confirm`.
- **Home CTA:** always pushes `/test-meals/order` (quota sheet only when exhausted); no active-order/history/address-resume routing.
- **Analytics catalog:** `test_meal_started|submitted|completed`, `guest_meal_*`; new names from product must map or extend carefully.
- **OpenSpec `actionContext.allowedEditRoots`:** backend repo only for this change home; mobile (`F:\befood\Software\befood_mobile`) and frontend (`F:\befood\Software\befood-frontend`) are required implementation targets called out in tasks but edited in those working trees.

## Goals / Non-Goals

**Goals:**

- One shared backend eligibility service + API shape for default date/period and open/closed reasons for Test + Guest.
- Confirm-without-address Test Meal with address assignment as a separate resource action; keep kitchen/ops on confirmed status.
- Customer cancel for Test + Guest gated by Meal OFF deadlines; Guest refund atomic with cancel.
- Mobile/Admin consume backend truth; remove hardcoded tomorrow defaults and hardcoded OFF clocks.

**Non-Goals:**

- Changing subscription meal-off `is_past_meal_cutoff` inequality to match Test/Guest closed-at-or-after.
- New pricing engines, Instant Meal, or new quota-restore policy for Test Meal lifetime accounting.
- Duplicate Meal OFF settings UI beyond existing `/admin/settings` (or Meal Close settings surface already used).

## Decisions

### 1. Shared `meal_order_window` eligibility service

**Choice:** Add `orders/services/meal_order_window.py` (name flexible) that:

1. Reads `get_meal_off_settings()` / `meal_off_business_now()`
2. For a service date + period, computes deadline via existing `meal_off_deadline`
3. Exposes `is_order_window_closed(...)` as `now >= deadline` for Test/Guest
4. Builds default date/period given package published-menu predicates
5. Returns structured period rows: `{period, is_open, deadline_at, reason_code, message_en, message_bn}`

Wire thin adapters from `test_meal` and `guest_meal` quote/create/cancel paths. Optionally expose `GET .../order-windows/` on both product prefixes or one shared customer endpoint consumed by both apps — prefer **shared service with product-specific thin views** to keep auth/eligibility gates (subscriber vs non-subscriber) at the edge.

**Alternatives:** Duplicate deadline math in each service — rejected. Change global `is_past_meal_cutoff` — rejected (breaks subscription at-exact-deadline behavior).

### 2. Closed-at-or-after vs subscription at-or-before

**Choice:** Keep `is_past_meal_cutoff` for subscription/meal-off. Test/Guest order+cancel call `is_order_window_closed` (`now >= deadline`). Document in specs.

### 3. Test Meal confirm without address

**Choice:**

- Make `address_public_id` optional on create serializer.
- Create `TestMealOrder` with `address=null`, empty snapshots, `order_status=confirmed`.
- Create `OrderDelivery` stop with empty/null address snapshots allowed (or minimal placeholders already used elsewhere); zone resolution deferred until address assign when needed for board.
- New endpoint e.g. `POST /api/v1/test-meals/orders/{public_id}/address/` (idempotent assign) that snapshots place onto order + linked delivery, sets `address_assigned_at`.
- New customer read for incomplete address: include `address_completion_required` / list incomplete orders on eligibility or a dedicated `GET .../address-completion/`.
- **Do not** add `address_pending` order status.

**Alternatives:** Keep address required at create — rejected by product. Hold kitchen until address — explicitly forbidden.

### 4. Fulfillment + dispatch gates

**Choice:** Kitchen cooking requirement / today-order-details continue to include confirmed Test Meals without address. Delivery dispatch / mark-out-for-delivery paths that need a physical address MUST validate address presence and return a clear error without cancelling the order.

### 5. Customer cancellation

**Choice:**

- Test Meal: `POST /api/v1/test-meals/orders/{public_id}/cancel/` — re-check status + `is_order_window_closed`; transition to cancelled; skip linked scheduled delivery; no wallet (Test Meal unpaid/manual). Quota: keep existing lifetime count (cancelled still counts) — report explicitly, do not invent restore.
- Guest Meal: `POST /api/v1/guest-meals/{public_id}/cancel/` — same deadline gate; inside `transaction.atomic()` update status, reverse demand counts, refund wallet per existing guest refund helpers if present (or mirror create-debit inverse with idempotent refund key).

### 6. Student package default

**Choice:** Prefer a stable identifier already on `MealCategory` (public_id from config/settings, occupation/package code, or `OrderWalletSettings`/feature flag field). If none exists, add a settings field `test_meal_default_package` (FK/public_id) rather than matching `"Student"` string. Mobile uses packages list order/flag from API (`is_default_for_test_meal`).

### 7. Menu preview

**Choice:** Mobile Test Meal reuses Guest Meal menu section patterns + existing monthly/published menu service used by Guest Meal cubit; pricing from existing Test Meal `quote` API. Backend does not add a parallel menu store.

### 8. Smart navigation (mobile)

**Choice:** Home CTA calls eligibility (extended) which returns `navigation_action`: `address_completion` | `history` | `order` | `history_quota_exhausted`, plus `active_order_public_id` / incomplete address order id. Client routes accordingly; address completion uses a root-level blocker (WillPopScope / go_router redirect) keyed off backend flag.

### 9. Analytics mapping

**Choice:** Extend `analytics/catalog.py` with product-requested names where no equivalent exists; map:

| Product name | Action |
|---|---|
| `test_meal_order_confirmed` | add or alias to post-create success (distinct from client `submitted`) |
| `test_meal_address_*` | new events |
| `test_meal_order_cancelled` | new |
| existing `test_meal_started/submitted/completed` | keep; document overlap |

Backend emits confirmation/cancel/refund; client emits UI funnel (view/select/pending navigation).

### 10. Admin frontend

**Choice:** Add columns/badges on `AdminTestMealsOrdersPage` / detail: Address Added/Not Added, `address_assigned_at`, confirm time, cancel fields. Do not remap order status chip based on address. Guest cancel metadata on guest detail similarly.

## Risks / Trade-offs

- **[Risk] OrderDelivery without address breaks zone/board assumptions** → Mitigation: audit board/kitchen filters; defer zone attach to address assign; add regression tests for null address scheduled stops.
- **[Risk] Closed-at-or-after confuses ops vs meal-off at exact second** → Mitigation: document inequality split; shared helper with named modes.
- **[Risk] Forced address navigation feels like order pending** → Mitigation: success copy + admin messaging that confirmation already happened; never change status.
- **[Risk] Guest refund double-pay on retry** → Mitigation: idempotent cancel endpoint + unique refund reference in same transaction.
- **[Risk] Cross-repo apply scope** → Mitigation: tasks split Backend / Mobile / Frontend; backend OpenSpec home cannot edit other roots from this change’s `allowedEditRoots` — implementers must open those repos when applying.

## Migration Plan

1. Ship backend eligibility + optional-address create + assign-address + cancel APIs (backward compatible: clients that still send address keep working).
2. Deploy admin serializers for address completion fields.
3. Release mobile consuming eligibility defaults, confirm-first flow, navigation blocker, cancels.
4. Roll forward only; no data backfill required for historical addressed orders. Optionally mark historical null-address rows (if any) with completion flags.
5. Rollback: feature-flag optional address path if needed; old mobile builds that require address continue to send it.

## Open Questions

- Exact stable Student package identifier in production data (public_id vs new settings FK) — resolve during apply by inspecting live `MealCategory` rows / settings; do not hardcode display name.
- Whether Guest Meal history already surfaces enough fields for cancel UX or needs API extras for `cancellation_deadline_at` — add to detail/list serializer if missing.
