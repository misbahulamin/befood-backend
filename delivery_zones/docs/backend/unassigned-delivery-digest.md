# Unassigned delivery digest (backend)

## Purpose

After each meal-off cutoff **+ 5 minutes**, email verified admins a deduped list of
customers who still lack an operational `CustomerProfile.delivery_sub_location`, so
ops can assign zone hierarchy while the work is still actionable.

Unassigned predicate = `delivery_sub_location IS NULL` (mirrored `delivery_location`
alone does **not** count as assigned).

### Candidate categories

| Category | Rule | User type label |
|----------|------|-----------------|
| A | Active meal subscription + null sub-location | Active Subscriber |
| B | Null sub-location **and** (quota-counting Test Meal order **or** currently Test Meal eligible: no active sub + remaining lifetime quota > 0) | Test Meal |

When a customer qualifies under both, they appear **once** as **Active Subscriber**.

Empty candidate lists do **not** send email, but the pass is still marked **completed**
in the ledger so the same service date + meal period is not retried as a send.

## Schedule gate

Gate = `meal_off_deadline(service_date, meal_period) + 5 minutes` in the
`MealOffSettings` timezone (default Asia/Dhaka). Lunch and dinner are gated
**independently**. Changing MealOffSettings moves the gate without a code or
crontab change.

Before the gate → `skipped_before_gate` (no email, no ledger row).

## Idempotency ledger

Model: `delivery_zones.UnassignedDeliveryDigestRun`

- Unique `(service_date, meal_period)`
- Statuses: `running` → `completed` / `failed`
- Second non-dry-run pass after `completed` → `already_completed` (no second email)

## Command

```bash
python manage.py send_unassigned_delivery_digest \
  [--meal-period lunch|dinner] \
  [--date YYYY-MM-DD] \
  [--force] \
  [--dry-run] \
  [--slot evening|night]
```

| Flag | Effect |
|------|--------|
| `--meal-period` | `lunch` or `dinner`. Omit to evaluate **both** independently. |
| `--date` | Business service date (defaults to MealOffSettings business today). |
| `--force` | Bypass the meal-off+5m gate (ops / tests). Still respects ledger completion. |
| `--dry-run` | Report counts only; **no** email and **no** ledger completion. |
| `--slot evening\|night` | **Deprecated** log label only; does not select meal period. Prefer `--meal-period`. |

## Managed cron

| Piece | Path / value |
|-------|----------------|
| Crontab | `* * * * *` UTC (every minute) |
| Wrapper | `scripts/cron/run_unassigned_delivery_digest.sh` |
| Shared env | `scripts/cron/_cron_env.sh` (absolute venv `PYTHON_BIN`) |
| Log | `logs/cron-unassigned-delivery-digest.log` |
| Installer | `scripts/cron/install_managed_cron.sh` |

Host cron is UTC. **`CRON_TZ` is not used.** Fixed `0 12` / `0 16` evening/night
digest lines are removed; send eligibility is runtime-gated from MealOffSettings.

## Email

- Recipients: `resolve_funding_admin_emails()` (verified ADMIN + active superusers)
- Subject (when sent): `[BeFood] Unassigned delivery subscribers — {lunch\|dinner} (N)`
- Columns: Name (clickable deep link), User Type, Meal Period, Zone status,
  Sub-location status, Phone, Email (`N/A` placeholders when missing)
- Deep link (navigation only, **not** an auth token):

```text
{FRONTEND_URL}/admin/customers/{public_id}?tab=delivery
```

`FRONTEND_URL` comes from settings (no hardcoded host). Existing admin session + API
permissions still enforce assignment on the SPA/API.

## Service entrypoints

- `delivery_zones.services.unassigned_digest.run_unassigned_delivery_digest`
- `delivery_zones.services.unassigned_digest.run_unassigned_delivery_digest_all_periods`
- Gate helpers: `compute_digest_gate_datetime`, `is_at_or_after_digest_gate`

## Frontend contract

See [unassigned-delivery-digest.md](../frontend/unassigned-delivery-digest.md) for the
Admin SPA deep-link / post-login return expectations.

## Dry-run / smoke

```bash
python manage.py send_unassigned_delivery_digest --dry-run --force --meal-period lunch
bash scripts/cron/run_unassigned_delivery_digest.sh
tail -n 50 logs/cron-unassigned-delivery-digest.log
```

## How to verify

- `delivery_zones.tests.test_unassigned_digest` — gate, ledger, Category A/B + dedupe,
  deep-link URL, empty skip / dry-run, command paths, installer minute schedule
- `bash -n scripts/cron/run_unassigned_delivery_digest.sh scripts/cron/install_managed_cron.sh`
