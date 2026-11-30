# Spec Delta

## Purpose

Defines scoped, idempotent subscription delivery-slot generation after menu publish and via daily cron so publish stays fast while active subscribers still receive rolling-horizon `OrderDelivery` rows for published months.

## ADDED Requirements

### Requirement: Post-publish delivery ensure is asynchronous

After a monthly menu schedule is successfully published and committed, the system SHALL enqueue subscription delivery ensure work outside the publish HTTP response path. The publish success response MUST NOT wait for all matching subscriptions to finish delivery creation.

#### Scenario: Publish returns before ensure finishes

- **WHEN** a verified admin successfully publishes a complete monthly menu schedule for a package with many active subscribers
- **THEN** the publish API returns success for the published schedule without blocking until every matching subscriber’s rolling-horizon deliveries have been created

#### Scenario: Ensure still runs after publish commit

- **WHEN** publish commits successfully
- **THEN** the system schedules delivery ensure for the published package so matching active subscriptions receive missing slots for published months within the rolling horizon

### Requirement: Post-publish ensure is scoped to the published package

Post-publish delivery ensure SHALL process only active subscriptions whose meal package matches the published schedule’s package. It MUST NOT require iterating unrelated packages’ active subscriptions as a precondition of completing ensure for the published package.

#### Scenario: Only matching package subscriptions are ensured after publish

- **WHEN** package A’s schedule is published and active subscriptions exist for packages A and B
- **THEN** the post-publish ensure path creates missing deliveries for package A subscribers and does not need to process package B subscribers to satisfy that publish’s ensure work

### Requirement: Delivery ensure remains idempotent

Subscription delivery ensure MUST create only missing `(service_date, meal_period)` slots for the rolling horizon and MUST NOT duplicate existing delivery rows or mutate existing delivery status as part of ensure.

#### Scenario: Re-running ensure does not duplicate slots

- **WHEN** ensure has already created slots for an active subscription through the rolling horizon and ensure runs again for the same subscription and horizon
- **THEN** no duplicate delivery rows are created and existing row statuses remain unchanged

### Requirement: Daily cron backfills subscription deliveries

The system SHALL provide a daily managed cron job that runs subscription delivery ensure for active subscriptions so rolling-horizon slots are filled even if a post-publish enqueue fails or the process restarts mid-job.

#### Scenario: Daily job fills missing published-month slots

- **WHEN** the daily delivery-ensure cron runs and an active subscription is missing slots for a month that already has a published menu within the rolling horizon
- **THEN** the job creates the missing slots idempotently and records run output in the managed cron log
