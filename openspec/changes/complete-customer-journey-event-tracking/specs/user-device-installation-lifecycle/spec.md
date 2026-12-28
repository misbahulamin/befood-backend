# Spec Delta

## Purpose

Durable device installation identity and lifecycle states for BeFood apps so admins can analyze active, inactive, and possibly removed installs without mistaking weak push signals for confirmed uninstalls.

## ADDED Requirements

### Requirement: Installations use durable installation identifiers
Each app install MUST have a durable `installation_id` that remains stable across app restarts and updates when local storage is preserved, and MUST become a new id after uninstall/reinstall that clears storage.

#### Scenario: Restart keeps installation id
- **WHEN** a customer restarts the app without clearing storage
- **THEN** analytics continues using the same `installation_id`

#### Scenario: Reinstall creates new installation id
- **WHEN** the app is uninstalled and reinstalled such that durable storage is cleared
- **THEN** a new `installation_id` is generated

### Requirement: Multi-device installs are supported per customer
A customer MAY have multiple active installations across devices/platforms. Admin installation history MUST list them without collapsing distinct installation ids.

#### Scenario: Phone and web installations coexist
- **WHEN** the same customer uses Flutter Android and Flutter Web with distinct installation ids
- **THEN** both installations appear in that customer's installation history

### Requirement: FCM invalid token is a weak uninstall signal only
Invalid or expired FCM tokens MUST mark an installation as possibly uninstalled (or equivalent weak state) and MUST NOT alone mark confirmed removal.

#### Scenario: Invalid FCM does not confirm uninstall
- **WHEN** push delivery reports an invalid FCM token for an installation
- **THEN** installation status becomes possibly_uninstalled (or documented equivalent) without confirmed_removal

### Requirement: App update is observable without new installation identity
When app version changes on the same durable installation, the system SHALL support tracking an update signal while keeping the same `installation_id`.

#### Scenario: Version change keeps installation id
- **WHEN** the customer updates the app version on the same install
- **THEN** `installation_id` remains unchanged and update-related analytics can record the new version
