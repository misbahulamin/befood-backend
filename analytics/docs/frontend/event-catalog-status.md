# Journey Event Catalog — Implementation Status

Central status board for the shared allowlist in `event-catalog.md`.
Update this file whenever a new customer feature adds tracking.

| event_name | ownership | Flutter | React legacy | Server emit | Admin surface | Test |
|------------|-----------|---------|--------------|-------------|---------------|------|
| app_opened | client | yes | yes | — | explorer/lifecycle | unit |
| session_started | client | yes | yes | — | explorer | unit |
| screen_view / page_view | client | yes | yes | — | screens | unit |
| scroll_depth | client | tracker | partial | — | screens | unit |
| registration_completed | server | mirror OK | mirror OK | yes | acquisition | unit |
| login_success | server | mirror OK | mirror OK | yes | acquisition | unit |
| home_viewed | client | call site | — | — | home | — |
| tap_for_balance | client | call site | — | — | home | — |
| package_card_impression | client | tracker | — | — | packages | unit |
| package_view | client | call site | yes | — | packages/funnel | unit |
| package_menu_viewed | client | route map | — | — | packages | — |
| subscribe_clicked | client | call site | — | — | packages/funnel | — |
| subscribe_started | client | call site + flow_id | yes | — | funnel | unit |
| subscription_completed | server | — | — | yes | funnel | unit |
| wallet_opened | client | call site | yes | — | wallet | — |
| recharge_started | client | call site + flow_id | — | — | funnel | — |
| recharge_submitted | client | call site | — | — | funnel | — |
| payment_number_copied | client | call site (no number) | — | — | wallet | privacy unit |
| wallet_recharge_success | server | — | — | yes | wallet/funnel | unit |
| meal_on / meal_off | client | call site | — | — | meals | — |
| test_meal_started / test_meal_submitted | client | call site + flow_id | — | completed=server | funnel | — |
| inbox_opened / support_* | client | route map | — | — | features | — |
| profile_* / referral_shared | client | route map | yes | — | features | — |

## Notes

- Primary customer path: Flutter native + Flutter Web (`app.befood.com.bd`).
- React customer routes in `befood-frontend` are legacy/secondary.
- Unknown event names are rejected by ingest; keep Backend + Flutter + React catalogs in lockstep.
