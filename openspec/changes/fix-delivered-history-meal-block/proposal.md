# Proposal

## Why

After a successful Mark Delivered, post-charge meal-stop can set `meal_service_blocked_low_balance=true` when the customer’s wallet falls below the meal-stop threshold. The deliveryman today-board (and today-summary) currently omit **all** rows for those customers—including already `delivered` stops—so the meal that was just completed disappears from Delivered History. Riders lose a permanent operational record even though delivery status and meal eligibility are separate concerns.

## What Changes

- Keep low-balance meal-stop exclusion for **pending / To Deliver** (`scheduled`) board rows so riders are not asked to deliver uncooked / blocked meals (intent of `filter-low-balance-from-deliveryman-board`).
- **Do not** omit `delivered` rows from `today-board?status=delivered` (or mixed status queries) solely because the customer later becomes meal-stop blocked, unsubscribed, or otherwise ineligible for future meals.
- Align `today-summary` delivered/pending counts with the same status-aware rule so KPI totals do not drop after a successful delivery that triggers meal-stop.
- Preserve existing Mark Delivered API behavior (zone scope, idempotency, 422 for already-blocked scheduled customers, post-charge meal-stop evaluation).
- Update deliveryman board docs and backend tests; verify Deliveryman Mobile App Delivered tab against the fixed API (no intentional client-side eligibility filter expected).

## Capabilities

### New Capabilities

- `deliveryman-completed-delivery-history`: Successfully completed (`delivered`) stops remain visible and countable on deliveryman Delivered History / today-board delivered views and today-summary delivered metrics regardless of later meal-stop, wallet, or subscription eligibility changes.
- `deliveryman-board-cooking-eligibility`: Status-aware cooking-eligibility filtering for the deliveryman board—low-balance meal-stop omission applies to scheduled/To Deliver rows only, not to completed delivery records (corrects the over-broad omit-all rule from change `filter-low-balance-from-deliveryman-board`, which was never synced into main `openspec/specs/`).

### Modified Capabilities

- (none under `openspec/specs/` — related main specs `wallet-meal-stop` and `post-meal-charge-meal-stop` stay as-is; meal eligibility and post-charge blocking remain unchanged.)

## Impact

- **Backend code:** `delivery_zones/services/board.py` (`zone_scoped_deliveries`, `build_deliveryman_board`), `delivery_zones/services/today_summary.py` (`build_deliveryman_today_summary`).
- **API (non-breaking shape):** `GET /user_management/deliveryman/deliveries/today-board/` and `.../today-summary/` — delivered lists/counts may include more rows when customers are meal-stop blocked after completion; scheduled/To Deliver behavior stays excluding blocked pending stops.
- **Docs:** `delivery_zones/docs/frontend/deliveryman-today-ops.md`, zone-based delivery board docs that state blanket low-balance omission.
- **Tests:** `delivery_zones/tests/test_zone_based_delivery.py` (extend beyond current omit-all scheduled cases).
- **Mobile (cross-repo):** `befood_deliveryman_mobile` Delivered tab consumes `status=delivered`; confirm no local filter by meal block; regression after mark-delivered when post-charge meal-stop fires. Implementation of this OpenSpec change is backend-scoped; mobile verification is a coordinated check outside `allowedEditRoots`.
- **Out of scope:** Changing meal-stop thresholds, kitchen demand exclusion, wallet charge logic, mark-delivered permissions, or exposing wallet balances on deliveryman payloads.
