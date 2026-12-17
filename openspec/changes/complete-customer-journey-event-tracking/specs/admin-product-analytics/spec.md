# Spec Delta

## Purpose

Verified-admin product analytics APIs and dashboard surfaces for BeFood overview KPIs, live exploration, multi-funnel conversion, package/screen performance, and segment-filtered exports.

## ADDED Requirements

### Requirement: Verified admins can load overview KPIs from real APIs
The system SHALL provide verified-admin overview analytics for registration counts, unique DAU/WAU/MAU, sessions, package views, subscription/recharge attempts and successes, conversion rates, and installation states. KPIs MUST come from analytics storage/services—not hardcoded UI values. Callers without verified-admin permission MUST receive `401`/`403`.

#### Scenario: Overview returns unique active users
- **WHEN** a verified admin requests overview for a date range with known seeded unique users
- **THEN** DAU/WAU/MAU match unique-user counts for that range

#### Scenario: Non-admin denied
- **WHEN** a non-admin requests overview analytics
- **THEN** the system responds `401` or `403`

### Requirement: Funnel conversion is sequential and safe when first stage is zero
Funnel APIs MUST compute stage-to-stage and overall conversion using defined sequential stages and conversion windows. When the first stage unique-user count is zero, conversion-from-first MUST be `null`/N/A/`—` and MUST NOT substitute a later stage as the baseline or report 100% from first.

#### Scenario: Zero first stage yields N/A conversion
- **WHEN** registration_completed users are 0 and a later stage has users
- **THEN** conversion-from-first for later stages is N/A/`—` (or null), not 100%

#### Scenario: Optional stage skip does not discard valid conversions
- **WHEN** a customer converts without an optional stage such as menu view
- **THEN** the completed conversion remains counted in the funnel's required-stage path as documented

### Requirement: Multiple named funnels are available
The system SHALL expose documented funnels for new-customer acquisition, subscription, recharge, and test-meal conversion, each with unique users, attempts, completed/abandoned counts, stage conversion, drop-off, and average time-to-conversion where data exists. New-customer and returning-customer funnels MUST remain distinct.

#### Scenario: Subscription funnel stages returned
- **WHEN** a verified admin requests the subscription funnel for a range with package and subscribe events
- **THEN** the response includes the documented subscription stages with user/attempt metrics

### Requirement: Event Explorer lists raw events without waiting for daily aggregation
The system SHALL provide a paginated verified-admin Event Explorer over raw events with filters for customer, event name/category, platform, date range, app version, session id, flow id, client/server source, and environment. Admins MUST be able to inspect allowlisted metadata for a selected event. Sensitive properties MUST remain excluded.

#### Scenario: Newly ingested event appears in explorer
- **WHEN** a client event is accepted into analytics storage
- **THEN** a verified admin can find that event in Event Explorer without waiting for daily aggregation

#### Scenario: Unsupported explorer filter rejected
- **WHEN** a client sends an unknown explorer filter key
- **THEN** the system returns `400`

### Requirement: Package and screen analytics are queryable
The system SHALL provide package performance metrics (impressions, viewers, detail/menu views, subscribe clicks/attempts/successes/abandons, conversion rates) and screen analytics (views, unique visitors, active time, entry/exit, scroll depth distribution, top previous/next screens). Package filtering and CSV export MUST be supported where documented.

#### Scenario: Package with many views and few subscriptions is visible
- **WHEN** a package has high detail views and low successful subscriptions in range
- **THEN** package analytics shows high view-to-subscription drop-off for that package id

### Requirement: Analytics filters are allowlisted with documented segment definitions
Admin analytics MUST accept only allowlisted period, platform, registration-source, segment, package, and environment filters. Each user segment MUST have a documented business definition. Unknown filter keys MUST return `400`.

#### Scenario: Active subscriber differs from active app user
- **WHEN** an admin filters active subscribers
- **THEN** the result set uses the subscriber definition and is not identical to active-app-user unless the customer satisfies both definitions

#### Scenario: Unsupported filter rejected
- **WHEN** a client sends an unknown analytics filter key
- **THEN** the system returns `400`

### Requirement: Filter changes update KPIs charts tables and CSV consistently
Changing allowlisted analytics filters MUST update overview KPIs, charts, tables, and CSV exports for the same filter set without mismatched counts across surfaces.

#### Scenario: CSV respects current filters
- **WHEN** a verified admin exports CSV with platform=android and last-7-days selected
- **THEN** the export contents reflect those filters

### Requirement: Admin dashboard is organized into documented tabs
The Admin User Analytics UI MUST present professional tab sections covering at least Overview, Live Activity, Acquisition & Registration, Platform & Devices, Engagement, Screen Analytics, Feature Usage, Package Analytics, Conversion Funnels, Wallet & Recharge, Meal Analytics, Retention & Churn, Customer Journey, and Event Explorer, each backed by real APIs.

#### Scenario: Tab loads real API data
- **WHEN** a verified admin opens the Package Analytics tab
- **THEN** the UI requests the package analytics API and renders returned data or empty/error states without mocked live KPIs
