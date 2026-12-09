# Tasks

## 1. Status-aware board queryset

- [x] 1.1 Update `zone_scoped_deliveries` in `delivery_zones/services/board.py` so default meal-stop exclusion omits only `scheduled` rows matching `low_balance_blocked_q()` (keep `include_low_balance_blocked=True` as full bypass) and verify docstring/comments match the new rule
- [x] 1.2 Confirm `build_deliveryman_board` and `build_deliveryman_today_summary` still call the shared helper without needing per-status `include_low_balance_blocked` overrides; spot-check that delivered-only and mixed status scopes inherit the narrowed exclude
- [x] 1.3 Add/extend unit or API tests in `delivery_zones/tests/test_zone_based_delivery.py` for: (a) scheduled board still omits blocked pending customers; (b) delivered board keeps a `delivered` row after `meal_service_blocked_low_balance=true`; (c) today-summary `delivered` count includes that stop while `pending` excludes blocked scheduled peers — verify the new tests pass and existing omit-scheduled cases still pass

## 2. Docs and mark-delivered regression lock

- [x] 2.1 Update `delivery_zones/docs/frontend/deliveryman-today-ops.md` (and any zone-based board doc that claims blanket low-balance omission) to state To Deliver omits meal-stop blocked scheduled stops while Delivered history retains completed rows; verify wording matches the implemented API
- [x] 2.2 Add or extend a mark-delivered → post-charge meal-stop → `today-board?status=delivered` (+ today-summary) regression test covering the user scenario (balance drops under threshold after successful mark) and verify it passes without changing mark-delivered / charge / meal-stop evaluation code
- [x] 2.3 Re-run focused deliveryman board/summary/mark suites (`delivery_zones/tests/test_zone_based_delivery.py` relevant cases) and verify mark-delivered 422 for already-blocked scheduled customers and idempotent delivered marks remain green

## 3. Cross-repo mobile verification

- [x] 3.1 In `befood_deliveryman_mobile`, confirm Delivered tab / history logic does not filter out rows by wallet or meal-block client-side (search board models/cubit/UI); note findings in the PR or change notes — verify no code change needed, or document the minimal app fix if a local filter is found (outside backend `allowedEditRoots`)
- [ ] 3.2 Manually or via emulator: mark a meal delivered for a customer who will fall below meal-stop after charge, open Delivered History / Delivered tab, and verify the completed stop remains visible and today-summary delivered count does not drop; also confirm To Deliver still hides other meal-stop blocked scheduled customers

## Workflow follow-up

- Archive this change after review when implementation and verification are complete.
- Optionally sync delta specs into main `openspec/specs/` during archive.
