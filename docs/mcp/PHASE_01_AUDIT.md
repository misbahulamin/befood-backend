# BeFood AI MCP Server — PHASE 01 Backend Audit & Discovery

**Status:** AUDIT ONLY (no implementation)  
**Audit date:** 2026-11-18  
**Repository audited:** `F:\befood\Software\befood-backend`  
**Note:** Request referenced `F:\befood\befood-backend`; this audit used the OpenSpec/workspace root above.  
**Timezone:** Asia/Dhaka (`core/settings/base.py`)  
**Method:** Read-only inspection of settings, models, services, URLs, permissions, management commands, and deployment workflow. No migrations, env changes, package installs, or business operations were executed.

---

## 1. Executive Summary

BeFood’s Django backend is a mature, service-oriented meal subscription platform. Domain logic already lives in reusable `*/services/` modules shared by DRF views and cron management commands. That pattern makes a **Central MCP Server feasible without a new Django project**, provided MCP tools wrap existing services and never reimplement wallet, subscription, or meal-charge rules.

**Recommended architecture:** Option B — **same repository, separate MCP ASGI/Streamable-HTTP process**, Django settings/ORM loaded, OAuth 2.1 resource-server auth for remote AI clients. Do **not** expose customer AuthSession tokens or Django superuser credentials to AI clients.

**Readiness snapshot:**
- Strong reuse for dashboard, customers, subscriptions, meals, wallet summaries, delivery zones, kitchen demand, profit/churn analytics, push campaigns, support, referrals.
- Partial/missing for live payment gateways, coupon checkout integration, campaign open/click attribution, general app session analytics, scheduled push sends, renewal modeling (open-ended subscriptions).
- Celery listed in requirements but **unused**; scheduling is cron + in-process threads.

**Phase 01 deliverable boundary:** this document + OpenSpec change `befood-ai-mcp-phase-01-audit`. Stop for review before implementation.

---

## 2. Existing Backend Architecture

### Stack (evidence)
| Concern | Finding | Evidence |
|---|---|---|
| Django | `Django>=5.2,<5.3` | `requirements.txt` |
| Python pin | UNKNOWN (bytecode implies 3.12) | `*.cpython-312.pyc`; no `.python-version` |
| API | DRF + drf-spectacular | `core/settings/base.py`, `core/urls.py` |
| Auth (API) | AuthSession + DRF Token (not wired JWT) | `user_management/authentication.py`, `REST_FRAMEWORK` |
| Realtime | Channels + Redis channel layer; support WS | `core/asgi.py`, `support/realtime/` |
| DB local | SQLite | `core/settings/local.py` |
| DB prod | PostgreSQL | `core/settings/prod.py` |
| Cache | Not configured (LocMem default) | settings inspection |
| Celery | Dependency present, **no app/beat usage** | no `celery.py` / `shared_task` |
| Background | Cron scripts + management commands; push via daemon thread | `scripts/cron/`, `notifications/services/notification_sender.py` |
| Media | Local or S3 via django-storages | `core/settings/aws_media.py`, `core/storage.py` |
| Push | firebase-admin FCM | `notifications/services/fcm_service.py` |
| Deploy | GitHub Actions → EC2, Gunicorn/Supervisor/Nginx | `.github/workflows/deploy.yml` |
| TIME_ZONE | `Asia/Dhaka`, `USE_TZ=True` | `core/settings/base.py` |

### Process topology
```
Clients (Mobile / Web Admin / Rider)
        │
        ▼
Nginx → Gunicorn (WSGI: core.wsgi) → Django/DRF APIs
        │
        ├─ Redis (Channels only, support WS via ASGI path — prod WS serving path UNKNOWN)
        ├─ Postgres
        ├─ Firebase FCM
        └─ Cron → manage.py commands (auto_deliver, wallet thresholds, digests)
```

### MCP implication
MCP can **reuse services directly** inside a Django-booted process. Prefer a **separate ASGI entrypoint/process** for Streamable HTTP rather than stuffing MCP into Gunicorn WSGI or coupling it to support websockets in `core/asgi.py`.

---

## 3. Django Apps and Module Inventory

**INSTALLED_APPS (first-party):** `business`, `core`, `permissions`, `user_management`, `meals`, `orders`, `delivery`, `payments`, `wallet`, `admin_wallet`, `inventory`, `service_area`, `delivery_zones`, `search`, `notifications`, `promotions`, `notices`, `announcements`, `sliders`, `assets`, `faqs`, `delivery_schedules`, `blogs`, `onahar`, `referrals`, `app_config`, `support`.

**Routed heavily:** `user_management`, `meals`, `orders`, `wallet`, `admin_wallet`, `inventory`, `delivery_zones`, `notifications`, `support`, `referrals`, `search`, `service_area`, content apps.

**Installed but weak/unrouted (evidence):**
- `payments` — models/viewsets exist; **`payments.api.urls` not included in `core/urls.py`**.
- `delivery` — installed; primary delivery ops live under `orders` + `delivery_zones`.
- `promotions` — Coupon/Promotion CRUD exists; **not wired into pricing/checkout**.

**Middleware:** CORS, Security, Sessions, Common, CSRF, Auth, Messages, XFrame; WhiteNoise inserted in prod.

**Permissions primitives:** `permissions.base_permissions.HasGroupPermission`; `user_management.api.permissions` (`IsVerifiedAdmin`, `IsVerifiedDeliveryman`, `HasCustomerProfile`, ownership perms); `user_management.services.admin_access.is_verified_admin`.

---

## 4. Business Models and Service Mapping

| Module | Status | Key models | Authoritative services |
|---|---|---|---|
| Dashboard / overview | IMPLEMENTED | AdminWallet*, OrderDelivery, Support* | `user_management/services/admin_dashboard.py::build_dashboard_summary` |
| Customers / auth | IMPLEMENTED | CustomerProfile, AuthSession, SocialIdentity, OTPs | `user_management/services/auth_*`, `google_oauth`, `facebook_oauth`, `phone_otp` |
| Profiles | IMPLEMENTED | CustomerProfile, Address, DeliveryPlace, preferences | `profile_*`, `delivery_place`, `delivery_preference` |
| Subscriptions | IMPLEMENTED | CustomerSubscription, SubscriptionCancellation | `orders/services/subscription_service.py` |
| Packages / pricing | IMPLEMENTED | MealCategory, MealCyclePlan, MonthlyMenuSlot | `meals/services/pricing.py`, `package_menu.py` |
| Daily meals / scheduling | IMPLEMENTED | OrderDelivery, MealOffSettings | `meal_off.py`, `order_delivery.py`, `ensure_subscription_deliveries` |
| Test / guest meals | IMPLEMENTED | TestMealOrder, GuestMealOrder, funnel/payment events | `orders/services/test_meal.py`, `guest_meal.py` |
| Menu management | IMPLEMENTED | MealCycle*, MonthlyMenu* | `menu_schedule.py`, `package_menu.py` |
| Wallet | IMPLEMENTED | Wallet, WalletTransaction | `wallet/services/ledger.py`, `funding.py`, `withdrawable.py` |
| Recharge verification | PARTIAL | WalletTransaction review fields | `funding.approve_recharge` / `reject_*`; gateway webhooks reserved unused |
| Withdrawals / liability | IMPLEMENTED | Wallet buckets; AdminWallet custody | `withdrawable.compute_maximum_withdrawable`, `meal_payment.compute_finalized_meal_liability` |
| Subscription cancel | IMPLEMENTED | SubscriptionCancellation, ChurnFollowUp | `subscription_service.cancel_subscription`, preview builders |
| Kitchen | IMPLEMENTED | MealDemandSnapshot, InventoryKitchenUsage | `orders/services/meal_demand.py` |
| Delivery | IMPLEMENTED | OrderDelivery logistics, DeliveryActivityLog | `order_delivery.mark_delivery`, `delivery_logistics` |
| Riders / zones | IMPLEMENTED | DeliveryZone/Location/SubLocation, RiderProfile | `delivery_zones/services/board.py`, `assignment.py` |
| Expenses / ops cost | IMPLEMENTED | AdminWalletTransaction, OperationalCostMonth | `admin_wallet/services/operations.py`, `meals/services/operational_cost*` |
| Marketing campaigns | IMPLEMENTED (push) | PushCampaign, PushCampaignRecipient | `notification_sender.py`, `notification_filter.py` |
| Firebase push | IMPLEMENTED | DeviceToken, PushLog | `fcm_service.py`, `device_service.py` |
| Support | IMPLEMENTED | SupportConversation, SupportMessage | `support/services/*`, Channels consumers |
| Admin / permissions | IMPLEMENTED | AdminProfile, groups | `admin_access.is_verified_admin`, HasGroupPermission |
| Analytics / events | PARTIAL | Search*Event, TestMealFunnelEvent, UserActivityLog | `search/services/analytics.py`, `churn.py`, profit analytics |
| Reports / export | PARTIAL | CSV churn/referrals; inventory report keys | `churn_customers_csv_response`, referral export, inventory reports |
| Promotions / coupons | PARTIAL | Coupon, Promotion | CRUD only; **not applied in charge paths** |
| Referrals | IMPLEMENTED | ReferralProfile/Relationship/Commission | `referrals/services/*` |

---

## 5. API and Permission Mapping

**Root:** `core/urls.py` — OpenAPI schema/docs; app includes under `/user_management/`, `/meals/`, `/orders/`, `/wallet/`, `/notifications/`, `/referrals/`, and many `/api/v1/...` + `/api/v1/web/...` mounts.

**Auth classes:** `user_management.authentication.AuthSessionAuthentication`, `rest_framework.authentication.TokenAuthentication`.  
**Default permission:** unset → DRF `AllowAny` unless view sets permissions (views generally set them).

**Admin gate:** `is_verified_admin` = superuser OR (`AdminProfile.is_verified` AND group `ADMIN` AND active).

**Client awareness:** web admin under `/api/v1/web/...`; customer/mobile leaner routes elsewhere. MCP should behave like a **privileged web-admin client**, not a mobile scanner, and still enforce object scope server-side.

---

## 6. Existing Business Rules

Authoritative paths (MCP MUST call these; must not re-code):

| Rule | Authority | Notes |
|---|---|---|
| Subscribe | `orders.services.subscription_service.subscribe_customer` | Min wallet balance; one active sub; period ⊆ package |
| Cancel | `cancel_subscription` + preview builders | `select_for_update`; past-cutoff slots preserved; cancel clears low-balance block |
| Meal-off / on | `orders.services.meal_off` | Cutoff from `MealOffSettings`; guest meals block meal-off |
| Slot generation | `ensure_subscription_deliveries` | Idempotent horizon; past cutoff → SKIPPED/SYSTEM |
| Mark delivered | `order_delivery.mark_delivery` | Charges wallet; guest/test/onahar/referral side effects |
| Meal charge | `orders.services.meal_payment.charge_delivered_meal` | Slot snapshot price; commission-first debit; idempotent |
| Liability | `compute_finalized_meal_liability` | Past-cutoff SCHEDULED charges |
| Withdrawable | `wallet.services.withdrawable.compute_maximum_withdrawable` | Active sub keeps meal-stop threshold |
| Funding review | `wallet.services.funding.approve_* / reject_*` | Admin review; AdminWallet custody sync; PlatformFloatError |
| Guest meal | `orders.services.guest_meal` | Active sub; monthly quota; wallet floor |
| Test meal | `orders.services.test_meal` | Non-subscribers; lifetime quota; manual payment; no wallet debit |
| Low balance | `orders.services.wallet_balance_thresholds` | Remind / block / resume; cron-driven |
| Push campaigns | `notifications.services.notification_sender` | Idempotency, fingerprint dedup, broadcast confirm >1000 |
| FCM send | `notifications.services.fcm_service.send_to_tokens` | Android/iOS vs web batches; invalid token deactivate |
| Zone board | `delivery_zones.services.board.build_deliveryman_board` | Zone-scoped; omits low-balance blocked |

**Concurrency / integrity:** widespread `@transaction.atomic`, `select_for_update` (often `of=('self',)` for nullable joins), idempotency keys on wallet/guest/test/campaigns, append-only audit logs on several domains.

---

## 7. Analytics Readiness and Missing Data

Business timezone: **Asia/Dhaka**. Residual risk: some `timezone.localdate()` call sites assume settings TZ matches process TZ.

| Metric | Data? | Sources | Gaps / limits |
|---|---|---|---|
| Total customers | YES | CustomerProfile | — |
| Active subscribers | YES | CustomerSubscription status=active | Open-ended; no expiry |
| Daily/monthly revenue | YES | MealProfitTransaction / charged deliveries | Recognized at delivery |
| Meals ordered / scheduled / delivered | YES | OrderDelivery status | Legacy Order rows still exist |
| Package revenue | YES | profit_analytics.package_breakdown | Ledger at delivery |
| Zone demand | YES | delivery_zones geo analytics | Current assignment bias |
| Retention / churn | YES | `user_management/services/churn.py` | Range limits; heuristics for at-risk |
| Renewal rate | PARTIAL | Win-back only | No renewal date model |
| Test meal conversion | YES | test_meal analytics + funnel events | — |
| Repeat purchases | PARTIAL | Derivable | No materialized metric |
| Acquisition | PARTIAL | signups + referrals | No UTM/campaign attribution |
| Expenses by category | YES | AdminWalletTransaction types | Manual posting |
| Food cost / meal | YES | MealProfitTransaction.food_cost | Snapshot-based |
| Delivery cost / meal | PARTIAL | rider_payment expense type only | Not per-delivery allocated |
| Gross margin | YES | profit ledger | Excludes delivery/gateway fees |
| Refund/withdraw liability | PARTIAL | withdrawable + liability helpers | No unified liability report |
| Rider productivity | YES | DeliveryManDailySummary | — |
| Campaign conversion | PARTIAL | sent/failed/skipped | **No open/click/order attribution** |

**Behavior events:** Only notable specialized instrumentation is `TestMealFunnelEvent` (+ search query/click). **Missing:** app sessions, screen views, package-view funnels, generic conversion events, notification `read_at`.

**Minimum future instrumentation (later phase):** session start/end, screen_view, package_view, checkout/subscribe funnel steps, push_open/push_click with campaign id, notification read receipts.

---

## 8. Marketing Infrastructure Assessment

| Capability | Status | Evidence / reuse |
|---|---|---|
| Segmentation (lifecycle) | YES | `orders/services/customer_lifecycle.py` |
| Active vs inactive | YES | subscription + lifecycle |
| Test→subscriber | YES | test_meal conversion analytics |
| First-time campaigns | PARTIAL | push infra only; no template automation |
| Renewal reminders | NOT FOUND | open-ended subs |
| Low wallet reminders | YES | wallet_balance_thresholds + notifications |
| Win-back | PARTIAL | ChurnFollowUp manual; no auto campaign |
| Retention campaigns | PARTIAL | at-risk signals exist; no automation |
| Promotional discounts | PARTIAL | Coupon models unused at charge time |
| Push campaigns | YES | create_campaign / enqueue_dispatch |
| BN/EN notifications | PARTIAL | Test meal BN/EN; most pushes English/free-form |
| Targeted dispatch | YES | notification_filter allowlist |
| Campaign scheduling | NOT FOUND | immediate thread dispatch |
| Performance metrics | PARTIAL | delivery totals only |
| Delivery tracking (FCM) | YES | recipient status + firebase_message_id |
| Campaign attribution | NOT FOUND | referral attribution only |
| Consent / opt-out | PARTIAL | NotificationPreference.push_enabled |
| Frequency control | PARTIAL | reminder once/day; no global cap |

**FCM:** `fcm_service._get_firebase_app` + `send_to_tokens`; platforms android/ios/web on `DeviceToken`; credentials path `credentials/firebase_service_account.json`. File presence on disk: UNKNOWN (not opened).

---

## 9. Proposed Read-Only MCP Tools

Compact catalog (full table in § inventory below). Principles: service reuse, pagination, Dhaka dates, redaction, no raw SQL.

Examples:
- `dashboard.get_summary` → `admin_dashboard.build_dashboard_summary`
- `customers.search` → admin customer queryset/filters
- `subscriptions.get_current` / `subscriptions.cancel_preview` (read)
- `meals.kitchen_today_requirement` → `meal_demand.build_kitchen_requirement`
- `wallet.get_summary` / `wallet.list_transactions`
- `finance.profit_dashboard` → `profit_analytics.dashboard_payload`
- `delivery.board` / `delivery.rider_summary`
- `marketing.churn_analytics` / `marketing.campaign_get`
- `support.list_conversations`

---

## 10. Proposed Action MCP Tools

| Action | Service | Risk | Preview/Confirm | Notes |
|---|---|---|---|---|
| Profile field update (limited) | profile services | LOW–MED | Confirm if PII | No phone overwrite without elevated scope |
| Subscription cancel | `cancel_subscription` | HIGH | Required | Reuse cancel preview |
| Meal-off / meal-on | `customer_meal_off/on` | MEDIUM | Required | Cutoff + guest rules |
| Support status / message (admin) | support services | LOW–MED | Confirm for outbound | Treat customer text as untrusted |
| Delivery mark (ops) | `mark_delivery` | HIGH | Required | Wallet charge side effect |
| Menu/package admin writes | meals services | MEDIUM | Required | Prefer draft ops first |
| Campaign create | `create_campaign` | MEDIUM | Required if broadcast | Reuse broadcast confirm |
| Campaign dispatch | `enqueue_dispatch` | HIGH | Required | Idempotent |
| Funding approve/reject | `funding.approve_*` | **PROHIBITED** (v1) | — | Money custody |
| Unrestricted wallet adjust | ledger adjust | **PROHIBITED** | — | — |
| External payout | — | **PROHIBITED** | — | No rail |

**Rule:** AI tool call ≠ user approval. Backend confirmation artifact mandatory for MEDIUM/HIGH.

---

## 11. Authentication and Security Assessment

### Current
- Customer/admin/rider APIs: AuthSession / Token.
- Admin: verified AdminProfile + ADMIN group.
- Support WS: Token query/header middleware.
- SimpleJWT in requirements but **not configured**.

### MCP recommendation (aligned with official MCP Authorization + Python SDK)
1. MCP server = OAuth 2.1 **resource server** (audience-bound bearer tokens).
2. Use SDK `streamable_http_app(token_verifier=..., auth=AuthSettings(...))`.
3. Protected Resource Metadata discovery; PKCE on clients; exact redirect URIs.
4. Map token subject → BeFood staff user; scopes: `mcp.read.*`, `mcp.write.*`, `mcp.pii`, role claims.
5. Never passthrough customer tokens to upstream; never log Authorization headers.
6. Field redaction; object-level checks; rate limits; idempotency; single-use confirmations.
7. Prompt-injection: customer/support content is data only.
8. Secrets via env/secret manager — do not add hardcoded credentials (pre-existing prod settings debt noted).

---

## 12. Recommended MCP Architecture

**Recommendation: OPTION B — Separate MCP ASGI process in the SAME repository.**

| Criterion | Option A (same process as Django ASGI) | Option B (separate ASGI process) |
|---|---|---|
| Reuse services | Yes | Yes |
| Isolation from customer API | Weak | Strong |
| Fits current Gunicorn deploy | Poor (WSGI) | Good (new supervisor program) |
| Auth clarity | Mixed middleware | Dedicated OAuth RS |
| Rollback | Harder | Stop MCP process |
| ORM async | Same challenge | Same challenge |

**Do not** create a new Django project unless a future blocking constraint appears (none found).

---

## 13. Existing Capabilities to Reuse

- Service layer across orders, wallet, admin_wallet, meals, notifications, delivery_zones, user_management, referrals, support, search, inventory.
- Admin dashboard, profit analytics, churn analytics, geo analytics, deliveryman summaries.
- Push campaign pipeline + FCM android/ios/web.
- Cancel preview + cutoff classification.
- Cron/management command patterns for batch ops.
- Permission primitives (`IsVerifiedAdmin`, groups).

---

## 14. Missing Capabilities to Develop

- MCP runtime app, OAuth RS, scopes, audit, confirmation store.
- Tool adapters + redaction/pagination layer.
- Campaign scheduling, open/click tracking, campaign→order attribution.
- General product analytics event pipeline.
- Coupon application in pricing (if marketing actions need discounts).
- Optional: renewal/expiry model if renewal campaigns required.
- Prod ASGI clarity for support WS (UNKNOWN today) — separate from MCP but related ops debt.
- Payment gateway webhooks (out of MCP v1 scope).

---

## 15. Risks and Compatibility Issues

| Risk | Impact | Mitigation |
|---|---|---|
| AI fan-out expensive queries | API/DB load | Caps, timeouts, read replicas later |
| PII in tool outputs | Privacy | Default redaction scopes |
| Dual business rule implementations | Money/meal errors | Service-only wrappers + tests |
| Concurrent cancel/meal-off/charge | Integrity | Keep existing locks; don’t bypass |
| Notification thread dispatch under MCP | Reliability | Prefer management command / bounded workers later |
| Prompt injection via tickets | Confused actions | Confirmation + untrusted-content policy |
| Regression on Flutter/rider/admin clients | Outage | MCP isolated process; regression suite |
| Pre-existing secrets-in-settings | Security debt | Track separately; don’t copy pattern |

**Regression tests to protect:** wallet charge idempotency, cancel preview/confirm, meal-off cutoff, funding approve float guard, FCM invalid-token handling, zone board low-balance exclusion.

---

## 16. Recommended Development Priorities

1. Finish review of this audit + OpenSpec change.  
2. Phase 02: lock IdP, hostname/audience, scope matrix, tool allowlists.  
3. Phase 03: MCP foundation + security.  
4. Phase 04: core read tools.  
5. Phase 05–06: analytics + marketing reads.  
6. Phase 07–08: confirmed actions + campaigns.  
7. Phase 09–10: hardening + production AI connector enablement.

---

## 17. Phase 02 Architecture Planning Inputs

Phase 02 must decide/document:
1. MCP public resource URL / audience string.
2. Authorization server (IdP) and staff SSO mapping rules.
3. Scope matrix: Owner/Admin, Finance, Operations, Marketing × read/write/PII.
4. v1 allowlisted read tools and action tools (from table below).
5. Confirmation UX for ChatGPT/Claude connectors (how humans approve).
6. Supervisor/Nginx topology and rate limits.
7. Data retention for MCP audit logs.
8. Explicit product sign-off that funding approve/payout remain PROHIBITED.
9. Instrumentation backlog for sessions/opens/clicks (post-v1).
10. Acceptance criteria: OAuth 401 without token; read tools match admin dashboard numbers within tolerance; cancel requires confirmation; stopping MCP does not affect Gunicorn APIs.

---

## MCP Tool Inventory Table

| Tool Name | Domain | Read/Write | Backend Source | Permission | Feasibility | Risk |
|---|---|---|---|---|---|---|
| `dashboard.get_summary` | A Dashboard | Read | `user_management.services.admin_dashboard.build_dashboard_summary` | Admin/Ops read | YES | LOW |
| `dashboard.current_meal_status` | A Dashboard | Read | `build_current_meal_status` | Ops read | YES | LOW |
| `customers.search` | B Customers | Read | `admin_customer` / people search services | Admin read | YES | LOW |
| `customers.get` | B Customers | Read | admin customer retrieve builders | Admin read (+PII scope) | YES | LOW |
| `customers.analytics` | B Customers | Read | `admin_customer_analytics.build_customer_analytics` | Admin read | YES | LOW |
| `subscriptions.get_current` | C Subscriptions | Read | subscription serializers/services | Ops read | YES | LOW |
| `subscriptions.cancel_preview` | C Subscriptions | Read | `build_cancel_classification_payload` | Ops read | YES | LOW |
| `subscriptions.cancel` | C Subscriptions | Write | `cancel_subscription` | Ops write + confirm | YES | HIGH |
| `meals.list_deliveries` | D Orders/Meals | Read | OrderDelivery querysets / history APIs | Ops read | YES | LOW |
| `meals.meal_off` | D Orders/Meals | Write | `meal_off.customer_meal_off` | Ops write + confirm | YES | MEDIUM |
| `meals.meal_on` | D Orders/Meals | Write | `meal_off.customer_meal_on` | Ops write + confirm | YES | MEDIUM |
| `meals.kitchen_requirement` | D Orders/Meals | Read | `meal_demand.build_kitchen_requirement` | Ops read | YES | LOW |
| `packages.list` | E Packages/Menus | Read | meals list/package_menu services | Ops/Marketing read | YES | LOW |
| `menus.today` | E Packages/Menus | Read | `meals.services.today_menu` / package_menu | Ops read | YES | LOW |
| `wallet.get_summary` | F Wallet | Read | wallet detail + withdrawable helpers | Finance/Ops read | YES | LOW |
| `wallet.list_transactions` | F Wallet | Read | WalletTransaction list | Finance read | YES | LOW |
| `wallet.funding_queue` | F Wallet | Read | AdminFundingRequest queryset | Finance read | YES | LOW |
| `delivery.board` | G Delivery | Read | `delivery_zones.services.board.build_deliveryman_board` | Ops read | YES | LOW |
| `delivery.rider_summary` | G Delivery | Read | `today_summary.build_deliveryman_today_summary` | Ops read | YES | LOW |
| `delivery.mark` | G Delivery | Write | `order_delivery.mark_delivery` | Ops write + confirm | YES | HIGH |
| `finance.admin_wallet_summary` | H Finance | Read | `admin_wallet.services.queries.wallet_summary` | Finance read | YES | LOW |
| `finance.profit_dashboard` | H Finance | Read | `profit_analytics.dashboard_payload` | Finance read | YES | LOW |
| `finance.expenses_list` | H Finance | Read | AdminWalletTransaction filters | Finance read | YES | LOW |
| `finance.post_expense` | H Finance | Write | `operations.post_expense` | Finance write + confirm | CAREFUL | HIGH |
| `support.list` | I Support | Read | support admin conversation APIs | Ops read | YES | LOW |
| `support.update_status` | I Support | Write | support conversation services | Ops write | YES | LOW–MED |
| `marketing.churn_analytics` | J Marketing | Read | `user_management.services.churn.build_churn_analytics` | Marketing/Admin read | YES | LOW |
| `marketing.lifecycle_segment` | J Marketing | Read | `customer_lifecycle.annotate_lifecycle` | Marketing read | YES | LOW |
| `marketing.campaign_list` | J Marketing | Read | PushCampaign admin list | Marketing read | YES | LOW |
| `marketing.campaign_create` | J Marketing | Write | `notification_sender.create_campaign` | Marketing write + confirm | YES | MEDIUM |
| `marketing.campaign_dispatch` | J Marketing | Write | `enqueue_dispatch` | Marketing write + confirm | YES | HIGH |
| `marketing.campaign_opens` | J Marketing | Read | — | — | NO (missing data) | — |
| `referrals.analytics` | J Marketing | Read | `referrals.services.queries.admin_analytics` | Marketing read | YES | LOW |
| `sql.execute` | — | — | — | — | **FORBIDDEN** | PROHIBITED |
| `wallet.adjust_balance` | F Wallet | Write | — | — | **FORBIDDEN** | PROHIBITED |
| `payments.payout` | F Wallet | Write | — | — | **FORBIDDEN** | PROHIBITED |
| `funding.approve` | F Wallet | Write | `funding.approve_*` | — | **FORBIDDEN v1** | PROHIBITED |

---

## Concise Audit Summary (A–E)

**A. Audit summary:** Production Django 5.2 service-oriented backend with strong domain services; suitable for MCP reuse; gaps in gateway payments, coupon application, campaign engagement analytics, and general product telemetry.

**B. Feasibility & tools:** Feasible now for read tools and carefully confirmed actions; inventory table above.

**C. Missing / uncertain:** Python pin; prod WS ASGI serving; Firebase file on disk; live bKash/SSLCommerz code; campaign scheduling; open/click metrics; customer language preference; delivery cost per meal allocation.

**D. Architecture:** Option B — same repo, separate MCP ASGI process, OAuth RS, service wrappers.

**E. Phase 02 plan:** Lock IdP/audience/scopes/allowlists/confirmation UX/deploy topology; keep money-moving tools prohibited; then proceed to foundation implementation only after review.

---

## STOP

Phase 01 complete. Wait for review before `/opsx-apply` or any MCP implementation.
