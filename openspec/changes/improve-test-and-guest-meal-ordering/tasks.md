# Tasks

## 1. Backend shared order-window eligibility

- [x] 1.1 Add shared meal-order window helper (deadline closed-at-or-after `now >= deadline`, default date/period, published-menu gates, bilingual reason codes) reusing `MealOffSettings` / `meal_off_deadline` without changing `is_past_meal_cutoff`, and verify unit tests cover midnight, post-lunch-only, post-both, and exact-deadline-closed cases
- [x] 1.2 Expose eligibility/order-window fields on Test Meal and Guest Meal customer read APIs (deadlines, period open flags, default date/period, empty-state), and verify API/serializer tests assert Asia/Dhaka business time and no hardcoded OFF clocks
- [x] 1.3 Document the shared eligibility contract in `orders/docs/backend/` (or frontend contract docs) and verify documented response fields match serializers

## 2. Backend Test Meal confirm-without-address + assign

- [x] 2.1 Make Test Meal create accept optional `address_public_id`, create confirmed order + fulfillment stop without address, keep idempotency, and verify tests prove confirm without address + double-submit idempotency
- [x] 2.2 Add assign-address endpoint (order public_id scoped, idempotent, snapshots onto order + delivery, `address_assigned_at`) plus customer detection of incomplete address completion, and verify assign/retry/duplicate tests pass
- [x] 2.3 Ensure kitchen/cooking list paths do not exclude confirmed Test Meals solely for missing address, while dispatch/out-for-delivery validates address presence without cancelling the order; verify with focused kitchen/dispatch tests
- [x] 2.4 Update Test Meal backend/frontend docs for confirm-first then address-assign flow and verify examples match APIs

## 3. Backend customer cancellation (Test + Guest)

- [x] 3.1 Add customer Test Meal cancel endpoint gated by order-window deadline + status; apply kitchen skip/side effects; keep existing lifetime quota accounting (cancelled still counts); verify before/at/after deadline and non-cancellable status tests
- [x] 3.2 Add customer Guest Meal cancel endpoint with atomic status + demand/rider count updates + wallet refund per existing policy (idempotent, no duplicate refund); verify cancel/refund/demand tests pass
- [x] 3.3 Return `cancellation_deadline_at` / can_cancel flags on Test and Guest Meal list/detail serializers and verify client-facing fields in serializer tests
- [x] 3.4 Document cancel APIs and refund/quota behavior (including Test Meal no-restore rule) in orders docs

## 4. Backend packages, admin visibility, analytics

- [x] 4.1 Resolve Student default package via stable id/settings (not display name), expose default flag on Test Meal packages API, and verify packages response marks the configured default when active
- [x] 4.2 Extend admin Test/Guest Meal serializers with address added/not added, address completion time, confirmation time, cancellation/refund fields without remapping order status; verify admin API tests
- [x] 4.3 Extend analytics catalog + backend emit for confirmation, address pending/completed, cancel, guest refund (reuse equivalents; no silent duplicates); verify catalog registration and emit tests
- [x] 4.4 Update analytics frontend/client docs mapping table for new/mapped event names

## 5. Mobile Test Meal + Guest Meal UX (`befood_mobile`)

- [x] 5.1 Replace tomorrow-hardcoded defaults with backend eligibility defaults for Test and Guest Meal; drive Lunch/Dinner enabled/disabled + deadline reasons from API; live-refresh when deadlines elapse; verify cubit/widget tests for the product time-table scenarios
- [x] 5.2 Add Test Meal menu/price preview (reuse Guest Meal menu section patterns + published menu + quote); default Student package when flagged; verify preview refresh on package/date/period change
- [x] 5.3 Implement confirm-first flow, bilingual success copy, forced address completion navigation blocker, restart resume from backend incomplete flag, and verify widget/integration tests for block/unblock and failed-confirm no address navigation
- [x] 5.4 Implement smart Home Test Meal routing (address completion / history with active first / order / quota-exhausted message) using backend navigation hints; verify home CTA tests
- [x] 5.5 Add Cancel Order UI + dialogs for Test and Guest Meal history/detail with disabled state + bilingual deadline messages; wire cancel APIs; verify cancel UI/cubit tests
- [x] 5.6 Instrument client analytics for view/select/menu/start/address-pending/history/quota events per catalog mapping; verify funnel helper tests or documented emit points
- [x] 5.7 Run `flutter analyze` and targeted Flutter tests for test_meal/guest_meal/home; record results (do not mark complete if failing)

## 6. Admin frontend (`befood-frontend`)

- [x] 6.1 Show Address Added/Not Added (+ timestamps) on Test Meal management list/detail without treating Not Added as pending status; verify component/hook tests or Story-level assertions
- [x] 6.2 Surface cancellation/refund fields on Test/Guest admin pages as API provides; verify types/API mapping tests
- [x] 6.3 Confirm Meal ON/OFF settings remain the single deadline source (no duplicate settings UI) and document any copy clarifying Test/Guest order+cancel use; verify settings page still patches existing meal-off endpoints

## 7. Cross-repo verification

- [x] 7.1 Execute backend scenario suite covering confirm-without-address → admin visible → kitchen not blocked → address force → restart resume → idempotent confirm → dispatch address gate; verify all listed cases pass or explicitly note unverified
- [x] 7.2 Execute deadline default-date / period disable / next-day advance / cancel before vs at-or-after deadline scenarios for Test and Guest; verify tests or manual checklist evidence
- [x] 7.3 Write short Implementation Report under this change folder listing features done, files touched, business-logic updates, tests run, and any unverified items not marked complete

## Workflow follow-up

- After implementation review, archive with `/opsx-archive` when acceptance evidence is complete.
- Sync delta specs to main specs if required by project archive workflow.
