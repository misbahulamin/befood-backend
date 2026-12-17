# Spec Delta

## Purpose

Defines evidence requirements for ten end-to-end product-analytics business scenarios spanning mobile/web registration, cross-platform usage, anonymous linking, offline sync, duplicates, sessions, uninstall signals, and admin accuracy.

## ADDED Requirements

### Requirement: Mobile registration attribution scenario
Verification SHALL confirm a new customer registering via the mobile path persists original registration source `mobile_app` immutably on the backend.

#### Scenario: Mobile source frozen
- **GIVEN** a customer completes registration through the Flutter app path
- **WHEN** the customer record and attribution fields are inspected
- **THEN** original source MUST be `mobile_app` and MUST NOT be overwritten by later web activity

### Requirement: Web registration attribution scenario
Verification SHALL confirm a new customer registering via the customer web path persists original registration source `web_app`.

#### Scenario: Web source frozen
- **GIVEN** a customer completes registration through the customer web app
- **WHEN** attribution is inspected
- **THEN** original source MUST be `web_app`

### Requirement: Cross-platform login preserves original source
Verification SHALL confirm a web-registered customer who later logs in on mobile keeps original source web while current platform reflects mobile usage.

#### Scenario: Original vs current platform distinction
- **GIVEN** a customer whose original source is `web_app`
- **AND** the customer authenticates on mobile
- **WHEN** admin customer analytics or attribution views are inspected
- **THEN** original registration source MUST remain web
- **AND** current platform MUST identify mobile usage separately

### Requirement: Anonymous activity links after login
Verification SHALL confirm pre-login activity associated with an anonymous id becomes linked to the authenticated customer after login without creating a second customer.

#### Scenario: Anonymous events attach to one customer
- **GIVEN** analytics events exist for an anonymous id before authentication
- **WHEN** the same client authenticates and subsequent ingest includes identity context
- **THEN** prior anonymous activity MUST link to that customer
- **AND** no duplicate customer MUST be created for the link operation

### Requirement: Offline mobile queue sync scenario
Verification SHALL confirm Flutter offline-enqueued events sync to Backend when connectivity returns, without deleting queue items before successful submission.

#### Scenario: Flush after reconnect
- **GIVEN** events were queued while offline
- **WHEN** connectivity is restored and flush succeeds
- **THEN** events MUST appear in Backend persistence
- **AND** queue removal MUST occur only after successful submission

### Requirement: Client and server business-event deduplication
Verification SHALL confirm that overlapping client and server emissions for the same subscription or wallet business action count as one analytics business event.

#### Scenario: Duplicate business keys suppressed
- **GIVEN** both client and server emit events for the same business outcome
- **WHEN** analytics storage is inspected for that outcome
- **THEN** exactly one authoritative business event MUST be counted for analytics

### Requirement: Session inactivity timeout scenario
Verification SHALL confirm inactivity beyond the configured 30-minute timeout creates a new analytics session rather than extending the prior session indefinitely.

#### Scenario: New session after timeout
- **GIVEN** a prior analytics session exists
- **AND** inactivity exceeds 30 minutes
- **WHEN** a new meaningful event arrives
- **THEN** a new session MUST be created

### Requirement: FCM invalid token is weak uninstall only
Verification SHALL confirm invalid/unregistered FCM handling marks an installation as possibly uninstalled (or equivalent weak signal) and MUST NOT alone mark confirmed removal.

#### Scenario: Weak uninstall signal
- **GIVEN** push delivery reports an invalid or unregistered FCM token
- **WHEN** installation lifecycle state is updated
- **THEN** status MUST reflect a weak/possibly-uninstalled signal
- **AND** confirmed removal MUST NOT be set from that signal alone

### Requirement: Dashboard accuracy against stored data
Verification SHALL compare Admin dashboard KPIs/charts for a sample period against Backend-stored events or aggregates and record mismatches.

#### Scenario: KPI matches aggregates
- **GIVEN** Backend has known analytics aggregates or events for a date range
- **WHEN** Admin overview KPIs for the same filters are inspected
- **THEN** displayed values MUST match Backend results within documented rounding rules
- **OR** mismatches MUST be marked FAIL/PARTIAL with evidence

### Requirement: Customer profile analytics accuracy
Verification SHALL compare a specific customer’s registration source, devices, activity summary, and timeline against Backend data for that customer.

#### Scenario: Profile surfaces match database
- **GIVEN** a known customer with product-analytics history
- **WHEN** admin customer Activity/Analytics views are inspected
- **THEN** registration source, device list, summary, and timeline MUST match Backend records
- **AND** sensitive fields MUST NOT appear in the timeline payload
