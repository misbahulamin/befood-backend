# Admin User Analytics (Frontend Integration)

## Base path

`/api/v1/web/analytics/`

Auth: verified admin Token. Header: `Authorization: Token <token>`.

## Endpoints

| Path | Purpose |
|------|---------|
| `GET overview/` | KPI cards + previous-period `change_pct` + `last_aggregated_at` + DAU/WAU/MAU semantics |
| `GET registration/` | Mobile vs web registration series |
| `GET platform/` | Platform / sessions / versions |
| `GET installations/` | Active / inactive / possibly vs confirmed |
| `GET engagement/` | Daily DAU series from aggregates |
| `GET features/` | Feature usage |
| `GET funnel/?funnel=subscription` | Named funnels (`acquisition`, `subscription`, `recharge`, `test_meal`, `legacy`) + attempts/abandons |
| `GET retention/` | Cohort retention |
| `GET explorer/` | Paginated raw Event Explorer (no daily-agg wait) |
| `GET packages/` | Package impressions / views / subscribe conversion |
| `GET screens/` | Screen views, scroll depth, top previous screens |
| `GET export/?dataset=packages` | CSV (`registration\|platform\|installations\|engagement\|features\|funnel\|retention\|packages\|screens`) |

Paths above match `analytics/api/web_urls.py`.

## Filters (allowlisted)

Common: `preset` (`today`, `last_7_days`, `last_30_days`, `this_month`, `previous_month`) **or** `from`+`to` (`YYYY-MM-DD`), optional `platform`, `registration_source`, `environment`, `app_version`, `os_name`, `device_type`, `package_id`, `segment`, `funnel`, `page`, `page_size`.

### Segment definitions

| Value | Meaning |
|-------|---------|
| `new` | First meaningful activity within the selected period |
| `returning` | Meaningful activity before period start and again in-range |
| `active_app_user` | Meaningful analytics activity in-range |
| `inactive_app_user` | Customer/installation known but no meaningful activity in-range |
| `subscriber` / `non_subscriber` | Live subscription state |
| `paying` / `non_paying` | Lifetime recharge/payment success vs none |

Unknown filter keys → `400`.

### Explorer-only filters

`customer_public_id`, `event_name`, `event_category`, `session_id` / `session_key`, `flow_id`, `event_source` (`client`\|`server`), `ordering`.

## Funnel honesty

When the first required stage has `users=0`, `conversion_pct_from_first` is `null` (UI should show N/A/`—`), never `100`.

Attempt metrics use non-empty `flow_id` with a 24h conversion window for abandonment.

## Per-customer CRM

| Path | Purpose |
|------|---------|
| `GET /api/v1/web/customers/{public_id}/product-analytics/summary/` | Summary |
| `GET .../product-analytics/installations/` | Devices |
| `GET .../product-analytics/timeline/` | Paginated product events |

Sibling under analytics app: `/api/v1/web/analytics/customers/{public_id}/...`

Summary includes `registration_source_display`: `legacy` (no attribution row), `unknown` (explicit missing evidence), or `mobile_app` / `web_app`. Never invent mobile/web without evidence.

## Frontend UI

Admin dashboard and customer tab are documented in `befood-frontend/docs/admin/user-analytics.md`.

- Dashboard route: `/admin/user-analytics` (tabbed suite)
- Customer detail → **App analytics** tab
