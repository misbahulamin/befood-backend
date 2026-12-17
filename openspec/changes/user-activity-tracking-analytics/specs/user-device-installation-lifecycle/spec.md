# Spec Delta

## Purpose

Tracks BeFood mobile (and optional web/PWA) installations with stable IDs and honest uninstall/removal signal states, without equating weak push-token failures to confirmed uninstalls.

## ADDED Requirements

### Requirement: Each install has a durable installation_id
The system SHALL persist device installations keyed by a client-generated UUID `installation_id`. App restart or app update MUST keep the same installation when the client resubmits the same ID. App reinstall MAY create a new installation. One customer MAY have multiple concurrent installations.

#### Scenario: Same installation_id updates last_seen
- **WHEN** an authenticated customer sends activity with an existing `installation_id`
- **THEN** the system updates that installation's last-seen/last-active fields and does not create a duplicate installation row

#### Scenario: Second device creates second installation
- **WHEN** the same customer sends activity with a new `installation_id` from another device
- **THEN** the system creates a distinct installation record linked to the same customer

### Requirement: Installation status uses explicit lifecycle states
Each installation MUST have a status in: `active`, `inactive`, `possibly_uninstalled`, `confirmed_removal`, or `unknown`. Status transitions MUST follow documented rules based on last meaningful activity and removal signals. Estimated or guessed uninstall dates MUST NOT be labeled as confirmed removal timestamps.

#### Scenario: Recent activity marks active
- **WHEN** an installation records meaningful app activity within the documented active window
- **THEN** its status is `active`

#### Scenario: Prolonged silence marks inactive
- **WHEN** an installation has no meaningful activity for the documented inactive threshold
- **THEN** its status becomes `inactive` (or remains inactive) without implying confirmed uninstall

### Requirement: Weak removal signals are not confirmed uninstalls
An FCM token invalid/unregistered response, token rotation, or similar push delivery failure MUST NOT by itself set status to `confirmed_removal`. Such signals MAY move an installation to `possibly_uninstalled` and MUST store detection date and `removal_signal_source` when applied. Confirmed removal requires a platform-supported removal event explicitly documented as reliable.

#### Scenario: Invalid FCM token is possible uninstall only
- **WHEN** push delivery reports an invalid/unregistered token for an installation
- **THEN** the system may mark `possibly_uninstalled` with signal source metadata and MUST NOT set `confirmed_removal` solely for that reason

#### Scenario: Confirmed removal only with reliable signal
- **WHEN** a documented reliable platform removal event is received for an installation
- **THEN** the system may set `confirmed_removal` and store detection date and source

### Requirement: Web/PWA tracks last activity instead of mobile uninstall
For web (and PWA when available), the system SHALL track browser/PWA installation or session identity and last activity. The system MUST NOT invent mobile-style confirmed uninstall timestamps for ordinary browser sessions.

#### Scenario: Web last activity updated
- **WHEN** a web customer records meaningful page activity under a web installation/session identity
- **THEN** last-active metadata updates without creating a mobile uninstall record
