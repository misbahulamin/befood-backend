# Spec Delta

## Purpose

Documents the shared BeFood first-party analytics event catalog and Flutter/web integration rules so clients emit consistent, privacy-safe events with offline retry.

## ADDED Requirements

### Requirement: Shared event catalog is documented
The system SHALL publish documentation listing allowlisted `event_name` values, categories, required properties, platform values, and which events are client-emitted versus authoritative server-emitted. Mobile and web MUST use the same event naming convention for comparable dashboard metrics.

#### Scenario: Docs list core lifecycle events
- **WHEN** an integrator opens the analytics client documentation
- **THEN** first open, session start/end, screen/page view, login/logout, and key business interaction event names are listed with meanings

#### Scenario: Server-authoritative events marked
- **WHEN** an integrator reads the catalog for subscription completed or recharge successful
- **THEN** the docs state these are server-authoritative and warn against creating duplicate analytics facts

### Requirement: Flutter installation and offline queue documented
Flutter docs MUST describe durable `installation_id` storage across restart/update, session and lifecycle tracking, offline local queueing, batch flush on connectivity restore, queue cleanup after success, and prohibition of sensitive fields in the local queue.

#### Scenario: Docs require stable installation_id
- **WHEN** a Flutter engineer follows the analytics integration guide
- **THEN** the guide instructs persisting installation UUID so updates/restarts do not mint a new ID

#### Scenario: Docs require offline batch sync
- **WHEN** the device is offline then reconnects
- **THEN** the guide specifies queuing events locally and flushing in batches without losing required events

### Requirement: Web tracking and anonymous linking documented
Web docs MUST describe page/session tracking, browser/OS/referrer capture rules, anonymous_id persistence, and safe linking after login. Docs MUST state that raw PII must not be placed in event properties.

#### Scenario: Docs cover anonymous link after login
- **WHEN** a web engineer implements analytics for guest browsing then login
- **THEN** the docs describe sending the same `anonymous_id` after auth so backend linking can occur
