# Engagement Aggregates

## Schedule

- Management command: `python manage.py aggregate_user_analytics_daily`
- Cron wrapper: `scripts/cron/run_aggregate_user_analytics.sh`
- Managed install: `scripts/cron/install_managed_cron.sh`
- Schedule: **20:30 UTC** (= **02:30 Asia/Dhaka** next calendar morning) for previous BD day

## Defaults

| Setting | Default |
|---------|---------|
| Analytics session timeout | 30 minutes (`ANALYTICS_SESSION_TIMEOUT_MINUTES`) |
| Calendar / periods | Asia/Dhaka |
| Meaningful activity | Catalog `counts_as_active=True` (screen/page views, feature actions, login, etc.) |
| Non-meaningful | `token_refresh`, `fcm_token_refresh`, `push_received`, `heartbeat`, … |

## Metrics

- **DAU**: distinct customers with meaningful events that Asia/Dhaka day
- **WAU / MAU**: distinct customers over last 7 / 30 days ending at selected period end
- **Retention**: Day-1 / Day-7 / Day-30 by registration cohort date + source
