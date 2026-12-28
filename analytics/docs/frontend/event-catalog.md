# Shared Product Analytics Event Catalog

Clients (Flutter + web) and server emitters MUST use these exact `event_name` values.
Unknown names are rejected by ingest. Property keys outside each event's allowlist are
dropped; sensitive keys are rejected by default (see Privacy).

Optional top-level ingest fields (backward compatible):

| Field | Notes |
|-------|-------|
| `flow_id` | UUID string for subscription/recharge attempt correlation |
| `environment` | `development` \| `staging` \| `production` |

## Lifecycle / navigation / engagement

| event_name | counts_as_active | server-owned | category |
|------------|------------------|--------------|----------|
| app_opened | yes | no | lifecycle |
| app_backgrounded | no | no | lifecycle |
| session_started | yes | no | session |
| session_ended | no | no | session |
| screen_view | yes | no | navigation |
| page_view | yes | no | navigation |
| scroll_depth | yes | no | engagement |

## Auth / push

| event_name | counts_as_active | server-owned |
|------------|------------------|--------------|
| registration_started | yes | no |
| registration_completed | yes | **yes** |
| login_started | yes | no |
| login_success | yes | **yes** |
| login_failed | yes | no |
| logout | yes | no |
| token_refresh | no | no |
| auth_token_refresh | no | no |
| fcm_token_refresh | no | no |
| push_received | no | no |
| push_opened | yes | no |

## Home

| event_name | notes |
|------------|-------|
| home_viewed | Home screen opened |
| home_cta_clicked | Named CTA tap |
| tap_for_balance | Balance reveal / tap-for-balance |

## Package / subscription

| event_name | counts_as_active | server-owned | notes |
|------------|------------------|--------------|-------|
| package_list_viewed | yes | no | |
| package_card_impression | yes | no | ≥50% visible ≥1s, session-deduped |
| package_view | yes | no | Package detail opened |
| package_menu_viewed | yes | no | Package menu screen |
| subscribe_clicked | yes | no | Subscribe button tap |
| subscribe_started | yes | no | Confirmation / flow start (`flow_id`) |
| subscription_method_selected | yes | no | |
| subscription_confirmed_clicked | yes | no | |
| subscription_completed | yes | **yes** | `subscription:{id}:completed` |
| subscription_cancelled | yes | **yes** | `subscription:{id}:cancelled` |

## Wallet / recharge

| event_name | counts_as_active | server-owned | notes |
|------------|------------------|--------------|-------|
| wallet_opened | yes | no | |
| recharge_started | yes | no | Mint `flow_id` |
| recharge_amount_selected | yes | no | Use `amount_tier`, not raw secrets |
| recharge_method_selected | yes | no | |
| recharge_submitted | yes | no | |
| payment_number_copied | yes | no | Store `copied_label` only — **never** the number |
| wallet_recharge_success | yes | **yes** | |
| wallet_recharge_failed | yes | **yes** | |
| wallet_recharge_rejected | yes | **yes** | |
| payment_success | yes | **yes** | |
| payment_failed | yes | **yes** | |

## Meal / test / guest

| event_name | server-owned |
|------------|--------------|
| meal_preference_updated | no |
| meal_skipped | no |
| meal_on | no |
| meal_off | no |
| meal_delivered | **yes** |
| first_meal_payment | **yes** |
| test_meal_started | no |
| test_meal_submitted | no |
| test_meal_completed | **yes** |
| test_meal_order_confirmed | **yes** (server emit on create; distinct from client `submitted`) |
| test_meal_address_pending | **yes** (confirm without address) |
| test_meal_address_completed | **yes** (assign-address success) |
| test_meal_order_cancelled | **yes** (customer/admin cancel) |
| guest_meal_started | no |
| guest_meal_submitted | no |
| guest_meal_ordered | **yes** |
| guest_meal_order_cancelled | **yes** |
| guest_meal_refunded | **yes** (wallet refund on cancel) |

## Inbox / support / profile

| event_name | notes |
|------------|-------|
| inbox_opened | |
| support_opened | |
| support_conversation_started | No chat body |
| support_message_sent | Metadata only — no message text |
| profile_opened | |
| profile_updated | |
| settings_opened | |
| referral_shared | |

## Ownership

Client UI clicks own interaction events. Financial/subscription/meal **success outcomes**
are server-authoritative and must include a stable `business_key` for client/server dedupe.

## Privacy

Never send: passwords, OTPs, tokens, PIN, chat bodies, raw email/phone, full street
address, payment/account numbers, IMEI/serial.

**Reject vs strip:** With `ANALYTICS_REJECT_SENSITIVE_PROPERTIES=true` (default), any
sensitive key causes a `422` reject of the event. When false, sensitive keys are
stripped and the remaining properties may still be stored.
