# Architecture

State of `main` in December 2026.

## System

```mermaid
flowchart LR
  app[Customer app: Android and Flutter Web] --> api
  web[React web: customer, admin, deliveryman] --> api
  api[Django REST API] --> db[(PostgreSQL)]
  api --> media[(S3 media)]
  api --> ext[SMS, email, FCM, Google and Facebook login]
  cron[Scheduled jobs] --> db
```

- Django 5.2, Django REST Framework, drf-spectacular, Channels (support chat), WhiteNoise.
- The API has about 500 operations under `/api/v1/`. Admin endpoints are under `/api/v1/web/`.
- Celery is listed in requirements but not used. Background work is cron plus short-lived threads.

## Clients

| Client | Repository |
| --- | --- |
| Customer Android app and Flutter Web | separate Flutter repository |
| React web: marketing, customer, admin, deliveryman | separate repository |

A backend change can affect all of them. See the compatibility rules in `PRODUCTION_SAFETY.md`.

## Apps

| Area | Apps |
| --- | --- |
| Accounts | `user_management`, `permissions` |
| Meals and orders | `meals`, `orders`, `inventory`, `operational_costs` |
| Money | `wallet`, `admin_wallet`, `referrals`, `onahar` |
| Delivery | `service_area`, `delivery_zones`, `delivery_schedules` |
| Communication | `notifications`, `support` |
| Content | `notices`, `announcements`, `sliders`, `faqs`, `policies`, `blogs`, `assets`, `app_config` |
| Shared | `core`, `business`, `search` |
| Not in use | `payments`, `delivery`, `promotions` |

Each app keeps its logic in `services/`, endpoints in `api/`, and models in `models.py`.

## Core data model

```mermaid
erDiagram
  CustomerProfile ||--|| Wallet : has
  Wallet ||--o{ WalletTransaction : records
  CustomerProfile ||--o{ CustomerSubscription : takes
  CustomerSubscription ||--o{ OrderDelivery : schedules
  OrderDelivery ||--o| WalletTransaction : "charged by"
  CustomerProfile ||--o{ DeliveryFeePayment : pays
```

- An `OrderDelivery` is unique per subscription, date and meal period.
- Deleting a customer profile cascades to its wallet and transactions, so customers are never deleted.

## Authentication

Clients send `Authorization: Token <key>`. Customers log in by email, phone OTP, Google or Facebook.
Permission classes separate admins, verified customers and verified deliverymen. Every new view must
declare its permission class explicitly.

## Scheduled jobs

Installed by `scripts/cron/install_managed_cron.sh` during deploy. Cron runs in UTC; times below are
Asia/Dhaka.

| Job | Time |
| --- | --- |
| Mark lunch and dinner delivered, and charge | 15:00 and 23:00 |
| Wallet thresholds | 08:00 and 20:00 |
| Unassigned delivery digest | 18:00 and 22:00 |
| Create upcoming deliveries | 04:00 |
| Monthly delivery fee | 08:30, 14:30 and 18:30 |
| Support auto-reply, long-block cancellation, low-balance skip | every minute |

## Deployment

`.github/workflows/deploy.yml` runs on every push to `main`, including documentation changes. It
updates the code on the server, installs requirements, runs checks and migrations, collects static
files, restarts the application and reinstalls the managed cron jobs. It does not run the test suite.
So test before merging.
