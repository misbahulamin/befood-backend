# User Activity Tracking — E2E Checklist Notes

Recorded during OpenSpec apply of `user-activity-tracking-analytics`.

## Backend automated coverage

Run (2026-12-12):

```bash
python manage.py test analytics.tests user_management.tests.test_registration_attribution -v 1
# → 42 tests OK

python manage.py migrate analytics --noinput
python manage.py aggregate_user_analytics_daily --dry-run
# → date=… dau=0 sessions=0 dry_run=True
```

Covers: model immutability, ingest idempotency/`409`, anonymous linking, session timeout, emit isolation, FCM≠confirmed, admin KPIs/filters/CSV/timeline, registration attribution freeze.

Managed cron installer references `scripts/cron/run_aggregate_user_analytics.sh`.

## Flutter client (`befood_mobile`)

Run (2026-12-12):

```bash
cd ../befood_mobile && flutter test test/analytics
# → All tests passed (42)
```

Covers: durable `installation_id`, privacy strip, offline→online flush clear-after-success, 30m session restart, lifecycle emitters, shared event catalog names. QA script: `befood_mobile/docs/analytics-qa.md`.

## Manual / cross-client checklist

| Scenario | Expected | Status |
|----------|----------|--------|
| Mobile signup stores `mobile_app` | Pending + frozen attribution | Covered by `test_registration_attribution` + Flutter `defaultMobileRegistrationAttribution` / `X-Registration-Source` |
| Web signup stores `web_app` | Same | Covered (backend + web client) |
| Later platform login does not rewrite source | Immutable attribution | Covered by model + attribution tests |
| Same account across platforms | Single customer + linked events | Covered by anonymous link test |
| Session idle > 30m starts new session | Two sessions | Covered by ingest session tests + Flutter session timeout test |
| Token refresh alone ∉ DAU | Aggregate dau=0 | Covered by aggregation tests |
| Client+server same business_key | One row | Covered by emit/business_key tests |
| FCM invalid → possibly_uninstalled only | Never confirmed alone | Covered by installation tests |
| Admin filters reject unknown keys | 400 | Covered by admin API tests |
| CSV export | text/csv | Covered by admin API tests |
| Flutter offline flush then online drain | Queue retained then cleared | Covered by `analytics_service_test` (11.4) |

## Client follow-ups

- Admin UI / web analytics: `befood-frontend` (tasks 9–10, 12 marked done).
- Flutter analytics module: `befood_mobile/lib/analytics/` + `docs/analytics-qa.md` (tasks 11.x done).
- Privacy Policy / legal copy updates remain outside the codebase if product requires them.
