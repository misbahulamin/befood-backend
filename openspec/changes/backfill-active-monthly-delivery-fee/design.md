# Design

## Context

See proposal.md — Why. Automated monthly billing only iterates `status=active` and `delivery_fee_method=monthly`. Legacy actives still have blank method from migration `orders.0027_subscription_delivery_fee_method`. Lunch/dinner/both is already on `meal_period_snapshot` and is read at bill time via `price_monthly_fee` — no preference backfill is required. Propose/apply must not open the AWS production database; production mutation happens only when ops runs the deployed command.

## Goals / Non-Goals

**Goals:**

- One explicit Django management command + small service helper to assign `monthly` to active blank-method subscriptions.
- Mandatory `--dry-run` path with clear counts before write.
- Minimal surface: only `delivery_fee_method` writes for the filter set.

**Non-Goals:**

- Connecting Cursor/agent to AWS RDS during propose or apply.
- Overwriting `per_meal` → `monthly` (out of default scope).
- Recomputing or writing fee snapshots, charging wallets, enabling automation flag, or changing cron schedules.
- Admin web UI for bulk assign (can come later; Django admin one-by-one already exists).

## Decisions

1. **Management command over raw SQL / one-off shell**  
   - **Why:** Repeatable, testable, documented flags, safer for production ops.  
   - **Alternative:** Ad-hoc `manage.py shell` update — rejected (no dry-run contract, easy to over-update).

2. **Filter: `status=ACTIVE` AND (`delivery_fee_method` ISNULL OR blank)** → set `'monthly'`  
   - **Why:** Matches legacy sentinel; leaves `per_meal` and already-`monthly` alone.  
   - **Alternative:** Force all actives to monthly including `per_meal` — rejected unless product explicitly asks; would change commercial terms for customers who chose per-meal.

3. **Service helper + `QuerySet.update(delivery_fee_method='monthly')` (or chunked update)**  
   - **Why:** Single-field update; avoids loading full models; no snapshot side effects.  
   - **Alternative:** Per-row `save()` with snapshot rebuild — rejected (user forbade other changes; billing recalculates amount at charge time).

4. **`updated_at` auto-touch is acceptable** if the model’s `auto_now` updates on `QuerySet.update` behavior of this project’s Django version; do not manually touch unrelated columns. Prefer documenting whatever Django does for `update()`.

5. **Command location:** `orders/management/commands/` (subscription owns the field) with optional thin helper under `orders/services/` or `wallet/services/` next to fee method helpers. Prefer `orders` to keep ownership with `CustomerSubscription`.

6. **Production runbook (ops, after deploy):**  
   1. SSH/deploy host with production settings.  
   2. `python manage.py <command> --dry-run` → record counts.  
   3. `python manage.py <command>` (write).  
   4. Re-query counts: blank active ≈ 0; monthly active increased by dry-run delta.  
   5. Do not run billing charge as part of this command.

## Risks / Trade-offs

- **[Risk] Accidental overwrite of `per_meal`** → Mitigation: filter excludes non-blank methods; tests assert exclusion; dry-run prints skipped `per_meal` count.  
- **[Risk] Ops runs write without dry-run** → Mitigation: help text stresses dry-run first; stdout prints filter description before write.  
- **[Risk] Assign then immediate cron charges mid-window** → Mitigation: expected once method is set; ops should know automation_enabled + billing window; out of this command’s scope.  
- **[Risk] Blank `meal_period_snapshot` on rare bad rows** → Mitigation: pre-check/report invalid preference counts in dry-run (read-only); do not invent preference; billing already fails those to review.  
- **[Trade-off] No fee snapshots on backfill** → Acceptable: monthly billing prices live; snapshots remain for subscribe-time display only.

## Migration Plan

1. Ship command + tests via normal deploy (no schema migration required).  
2. Ops dry-run on AWS production → approve counts.  
3. Ops write run once.  
4. Verify: active blank method count; sample rows; cron eligibility query matches expected monthly actives.  
5. Rollback: if needed, restore blank only for rows that were blank before (keep a dry-run ID list or timestamp window); do not blanket-null all monthly (would wipe intentional new subscribers). Prefer exporting PKs during dry-run/write for precise rollback.

## Open Questions

- None for default scope. If product later wants force-overwrite of `per_meal` → `monthly`, that is a separate explicit flag and spec change.
