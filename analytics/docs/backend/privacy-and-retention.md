# Privacy, Retention, and Admin RBAC

## Retention defaults

| Data | Default |
|------|---------|
| Raw events | `ANALYTICS_RAW_EVENT_RETENTION_DAYS` (settings; often 90–180) |
| Daily / retention aggregates | Longer-lived; **not** deleted by the purge command |

### Enforcement

- Management command: `python manage.py purge_user_analytics_events [--dry-run] [--batch-size N]`
- Deletes `UserActivityEvent` with `received_at` older than the retention cutoff only.
- Cron wrapper: `scripts/cron/run_purge_user_analytics_events.sh` (weekly via `install_managed_cron.sh`).
- Production first destructive run requires operator dry-run impact review.

## Admin RBAC

Admin analytics endpoints require **verified admin** (`IsVerifiedAdmin`). Non-admins receive `401`/`403`. Customer product timelines never expose passwords, OTPs, tokens, chat bodies, or payment credentials.

## Privacy Policy notes (product/legal)

Call out first-party product analytics, installation identifiers (random UUIDs, not IMEI), session metrics, and retention windows. FCM token invalidation is a weak uninstall signal only.
