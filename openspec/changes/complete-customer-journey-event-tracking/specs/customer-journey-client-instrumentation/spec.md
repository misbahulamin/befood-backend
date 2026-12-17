# Spec Delta

## Purpose

Real client-side instrumentation of BeFood customer journeys on Flutter (native and Flutter Web primary customer app) and remaining React customer surfaces so interactions become persisted analytics—not catalog-only stubs.

## ADDED Requirements

### Requirement: Primary customer app emits journey events from real interactions
The Flutter customer application (including Flutter Web serving `app.befood.com.bd`) MUST emit allowlisted analytics events from real user interactions for lifecycle, auth steps, home features, package list/detail/menu/subscribe, subscription funnel steps, wallet/recharge steps, meal on/off, test/guest meal, inbox/support, and profile/settings flows. Route observation alone is insufficient when buttons/screens require explicit interaction events.

#### Scenario: Package details open emits package_view
- **WHEN** a customer opens a package details screen in the Flutter app
- **THEN** a `package_view` event is queued with package identifiers and source screen

#### Scenario: Subscribe button click emits subscribe_clicked
- **WHEN** a customer taps Subscribe on a package screen
- **THEN** a `subscribe_clicked` event is queued before or as the confirmation flow starts

### Requirement: Package card impressions use visibility thresholds
Package card impressions MUST fire only when at least 50% of the card is visible for at least one second, and MUST NOT duplicate for rebuilds/scroll jitter of the same card within the documented dedupe window.

#### Scenario: Brief flash does not count as impression
- **WHEN** a package card is visible for less than one second or less than 50% area
- **THEN** no `package_card_impression` is emitted for that visibility

#### Scenario: Rebuild does not duplicate impression
- **WHEN** the same package card already recorded an impression in the current session/dedupe window and rebuilds
- **THEN** a second impression is not emitted

### Requirement: Clients use durable offline queue with batch flush
Clients MUST persist events in a local queue, submit in batches, keep events until acknowledgement, retry with backoff, avoid head-of-line blocking by permanently invalid events, enforce queue size/expiry limits, and support faster flush after critical flow completions. Analytics failures MUST NOT break login, subscription, recharge, or meal flows.

#### Scenario: Offline events sync when online
- **WHEN** events are queued while offline and connectivity returns
- **THEN** the client syncs queued events to the backend batch ingest endpoint

#### Scenario: Partial batch failure retains unacked events
- **WHEN** a batch partially fails
- **THEN** unacknowledged events remain queued for retry while acknowledged events are cleared

### Requirement: Development debug logging traces event lifecycle
In development/debug builds, clients MUST log event created, queued, submitted, accepted, rejected (with safe reason/status), retried, deduplicated, and synchronized states without printing secrets. Production builds MUST keep verbose analytics logging off by default.

#### Scenario: Rejected event shows reason in debug
- **WHEN** backend rejects an event during development
- **THEN** the debug log shows a safe rejection reason and HTTP status without sensitive payload values

### Requirement: Scroll and engagement tracking is milestone-based
Where scroll depth is tracked, clients MUST emit 25/50/75/100% milestones at most once per session per screen and MUST NOT emit per-pixel, touch-coordinate, or animation-frame spam that materially harms scroll performance, bandwidth, or battery.

#### Scenario: Scroll milestones once per screen session
- **WHEN** a customer scrolls a tracked screen past 50% twice in one session
- **THEN** the 50% milestone is recorded once for that screen session

### Requirement: React customer surfaces remain consistent if live
If React customer routes remain reachable and emit analytics, they MUST use the same event names, privacy rules, and session continuity rules as Flutter. Marketing-only pages that are not the primary customer app MUST NOT be treated as the sole source of customer journey truth for `app.befood.com.bd`.

#### Scenario: Flutter Web is primary for app.befood.com.bd
- **WHEN** verifying customer journey tracking for `https://app.befood.com.bd`
- **THEN** instrumentation and E2E checks prioritize the Flutter Web/customer app path
