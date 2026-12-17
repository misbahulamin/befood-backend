# Proposal

## Why

Ops need the unassigned-delivery digest to fire right after each meal-off cutoff (when assignment work is still actionable), to include Test Meal customers who also lack a delivery sub-location, and to jump from the email straight into that customer’s assignment UI. The current job uses fixed UTC evening/night times and subscriber-only rows with plain-text names, so cutoffs can drift when MealOffSettings change and Test Meal riders are missed.

## What Changes

- Replace fixed `evening`/`night` crontab times with a **self-gated** schedule: run after each period’s `MealOffSettings` deadline **+ 5 minutes** (lunch and dinner tracked separately), following the existing minute-cron + runtime-gate pattern used by auto meal-skip / long meal-block cancel.
- Extend digest candidates to **Category A** (active subscribers with null `delivery_sub_location`) **and Category B** (Test Meal users who have taken a counting Test Meal order **or** are currently eligible per existing `eligibility_for_customer`, also with null sub-location), **deduped by customer**.
- Enrich the admin email: user type, relevant meal period, zone/sub-location status, and a **clickable absolute name link** into Admin Customer 360 assignment deep link (`FRONTEND_URL` + `/admin/customers/{public_id}` + assignment tab query). Links are not auth tokens; existing admin permissions stay enforced on FE/API.
- Persist per-`(service_date, meal_period)` send/completion ledger so retries and scheduler restarts do not double-send the same meal digest.
- Update managed cron installer/wrapper, tests, and `delivery_zones/docs/backend/unassigned-delivery-digest.md` (project app-doc path; not a new root `docs/backend/` tree).

## Capabilities

### New Capabilities

- `admin-unassigned-delivery-digest`: Meal-off+5m gated lunch/dinner digest of unassigned active subscribers and Test Meal users, with idempotent send, enriched email, and admin deep links (capability lived only under prior changes; promote here as the durable home).

### Modified Capabilities

- `managed-cron-install`: Register the unassigned-digest job for minute-level (or equivalent gated) invocation instead of fixed 12:00/16:00 UTC evening/night slots.
- `managed-cron-runtime`: Document/require the new UTC crontab entry and wrapper behavior for the gated unassigned-digest command (no hardcoded business clock times in crontab comments as the source of truth).

## Impact

- **Backend:** `delivery_zones/services/unassigned_digest.py`, management command, new small run-ledger model/migration (mirror `AutoMealSkipRun`), tests, docs under `delivery_zones/docs/`.
- **Cron:** `scripts/cron/run_unassigned_delivery_digest.sh`, `scripts/cron/install_managed_cron.sh` (remove static evening/night pair; add gated runner like auto-skip).
- **Settings:** reuse `MealOffSettings` + `FRONTEND_URL`; no hardcoded meal-off clocks.
- **Frontend (separate repo):** Admin SPA must honor deep-link tab (e.g. `?tab=delivery`) and post-login return to that URL; backend ships the absolute URL contract and docs — FE change may be required if tab query is not already implemented.
- **Recipients:** keep `resolve_funding_admin_emails()`; empty candidate lists still skip send.
