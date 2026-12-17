# Tasks

## 1. Run ledger and schedule gate

- [x] 1.1 Add `UnassignedDeliveryDigestRun` model (unique `service_date` + `meal_period`, status running/completed/failed, counts, timestamps) plus migration under `delivery_zones` and verify `makemigrations` / migrate apply cleanly on a fresh test DB
- [x] 1.2 Implement gate helpers (`compute_digest_gate_datetime` = `meal_off_deadline` + 5 minutes; `is_at_or_after_digest_gate`) using MealOffSettings timezone and verify unit tests cover lunch/dinner due vs before-gate and that changing meal-off time moves the gate
- [x] 1.3 Implement claim/resume/complete ledger helpers (mirror `AutoMealSkipRun` reclaim pattern) and verify tests prove second successful send for the same date+period is blocked while lunch vs dinner remain independent

## 2. Candidate query and email

- [x] 2.1 Extend digest candidate builder for Category A (active subscription + null `delivery_sub_location`) and Category B (quota-counting Test Meal order **or** existing Test Meal eligibility equivalent + null sub-location), dedupe by customer with Active Subscriber label preference, and verify include/exclude/dedupe unit tests from the spec scenarios
- [x] 2.2 Enrich row/email payload with user type, relevant meal period, zone/sub-location status, phone, email placeholders, and absolute name deep link `{FRONTEND_URL}/admin/customers/{public_id}?tab=delivery` (confirm tab key against Admin SPA if available during apply) and verify HTML contains clickable absolute links without hardcoded hosts
- [x] 2.3 Wire `run_unassigned_delivery_digest` for per-period gate → claim → build → empty-skip / send → complete; keep `resolve_funding_admin_emails`; verify empty list sends no mail but marks complete, non-empty sends once, dry-run neither sends nor completes ledger

## 3. Command and managed cron

- [x] 3.1 Update `send_unassigned_delivery_digest` for `--meal-period lunch|dinner` (optional = both), `--date`, `--force`, `--dry-run`; deprecate `--slot evening|night` without breaking callers and verify command help + dry-run/force paths via management-command tests
- [x] 3.2 Update `run_unassigned_delivery_digest.sh` to drop slot args and invoke the gated command; update `install_managed_cron.sh` to every-minute UTC digest job and remove fixed `0 12`/`0 16` evening/night lines; verify installer smoke / `bash -n` and that managed block no longer contains those fixed digest schedules
- [x] 3.3 Extend `delivery_zones/tests/test_unassigned_digest.py` (and installer schedule assertions if present) for gate, ledger, Test Meal inclusion, deep-link URL, and cron schedule regression; verify `python manage.py test delivery_zones.tests.test_unassigned_digest` passes

## 4. Documentation

- [x] 4.1 Rewrite `delivery_zones/docs/backend/unassigned-delivery-digest.md` for meal-off+5m gating, lunch/dinner ledger, Category A/B + dedupe, email columns/deep links, FE login/tab contract, and config (`FRONTEND_URL`, MealOffSettings); verify doc matches implemented command flags and crontab
- [x] 4.2 Add or update a short frontend note (in that backend doc or `delivery_zones/docs/frontend/`) describing Admin deep-link `?tab=delivery`, post-login return, and that email links are not auth; verify the documented URL shape matches the email builder

## Workflow follow-up

- After implementation and review, archive with `/opsx-archive`.
- Call out any required Admin SPA tab deep-link work if `?tab=delivery` is not already supported.
