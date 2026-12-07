# Design

## Context

See `proposal.md` for why. Observed root cause: `zone_scoped_deliveries(..., include_low_balance_blocked=False)` always does `qs.exclude(low_balance_blocked_q())`, and both `build_deliveryman_board` and `build_deliveryman_today_summary` call it that way. After Mark Delivered, `charge_delivered_meal` → `evaluate_meal_stop_after_debit` can set `meal_service_blocked_low_balance=true`; the next `status=delivered` board fetch then drops the completed row. Prior change `filter-low-balance-from-deliveryman-board` intentionally hid blocked customers for cooking parity but did not distinguish delivery status. Mark Delivered itself and `OrderDelivery` persistence are fine—the bug is read-path filtering.

Constraints: keep API response shape; keep scheduled/To Deliver cooking parity; do not expose wallet balances; backend OpenSpec apply is scoped to `befood-backend` (mobile verification is coordinated outside this root).

## Goals / Non-Goals

**Goals:**

- Status-aware low-balance filtering: omit blocked **scheduled** stops; keep blocked customers’ **delivered** stops on board/summary.
- Preserve mark-delivered, zone scoping, idempotency, and 422 for already-blocked scheduled marks.
- Document and test the Delivered-history permanence path (including post-charge meal-stop).

**Non-Goals:**

- Changing meal-stop thresholds, kitchen demand/order-details exclusion, or wallet debit rules.
- New deliveryman history endpoints or multi-day archives beyond today’s active meal window.
- Mobile UI redesign; only verify the app still renders API-returned delivered rows.

## Decisions

### 1. Narrow the exclude predicate instead of a new endpoint

**Choice:** In `zone_scoped_deliveries`, when `include_low_balance_blocked` is false, exclude only rows that match `low_balance_blocked_q()` **and** `status=SCHEDULED` (not all blocked-customer rows).

**Why:** One shared helper feeds board + summary; delivered-only and mixed-status queries then behave correctly without callers remembering a special flag. Scheduled-only To Deliver stays equivalent to today’s omit-all-blocked behavior.

**Alternatives considered:**

- Pass `include_low_balance_blocked=True` only for `status=delivered` — fails for today-summary, which loads scheduled+delivered in one query.
- Two queries merged in summary/board — more code, easy to drift.
- Client-side cache of last marked delivery — paper over backend; breaks refresh/relogin.

### 2. Keep `include_low_balance_blocked` as the escape hatch

**Choice:** Leave the existing boolean; when true, apply no meal-stop exclude (ops/debug). Default false uses the narrowed scheduled-only exclude.

**Why:** Minimal API/surface change for any callers already passing the flag.

### 3. Do not change mark-delivered or post-charge meal-stop

**Choice:** Leave `order_delivery` mark path and `evaluate_meal_stop_after_debit` untouched.

**Why:** Specs `post-meal-charge-meal-stop` / `wallet-meal-stop` are correct; eligibility for *future* meals should still flip after debit. Only history visibility is wrong.

### 4. Docs + tests carry the regression lock

**Choice:** Update deliveryman today-ops / zone board docs and add an API test: mark delivered → force/assert meal-stop → `today-board?status=delivered` and today-summary still include the stop; scheduled board still omits other blocked scheduled peers.

**Why:** Prior tests (`test_deliveryman_board_omits_low_balance_blocked_customers`) only covered scheduled seeds and would not catch this regression.

### 5. Mobile verification outside backend apply root

**Choice:** Task list includes a coordinated check on `befood_deliveryman_mobile` (Delivered tab after mark when balance drops under threshold). No mobile code change expected unless a local filter is found.

**Why:** Symptom is app-visible; filter bug is server-side. This change’s `allowedEditRoots` is backend-only.

## Risks / Trade-offs

- **[Risk]** Existing tests/docs that imply “all blocked customers omitted from board” become incomplete → **Mitigation:** Update those tests/docs to status-aware wording; keep scheduled-only cases green.
- **[Risk]** Delivered tab shows customers who are currently meal-blocked (rider might try to interpret as still deliverable) → **Mitigation:** Row status remains `delivered`; Mark Delivered stays hidden on Delivered tab in the app; docs clarify history vs eligibility.
- **[Risk]** `low_balance_blocked_q()` covers subscription/order parents but may omit test-meal-only parent paths → **Mitigation:** Confirm test-meal board rows during implementation; extend Q only if a real gap appears (out of primary bug path).
- **[Trade-off]** Slightly larger delivered lists vs cooking-only purity → Accepted; completed work must remain auditable.

## Migration Plan

1. Deploy backend change (query filter only; no schema migration).
2. Smoke: mark delivered on a customer who will fall below meal-stop; open Delivered tab / hit `status=delivered` + today-summary.
3. Rollback: revert the predicate change; no data repair needed (rows were never deleted).

## Open Questions

None — root cause and status-aware filter approach are confirmed from current code and the user scenario.
