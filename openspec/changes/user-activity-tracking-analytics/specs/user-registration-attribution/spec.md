# Spec Delta

## Purpose

Immutable registration attribution for each BeFood customer so original signup platform and acquisition context stay stable while later usage platforms can change.

## ADDED Requirements

### Requirement: Registration source is captured at first registration
When a customer first registers, the system SHALL persist a registration source of `mobile_app` or `web_app` based on client-provided platform context (header and/or body field as documented). Registration datetime MUST be stored. Missing or invalid source on new registration MUST be rejected or mapped only through a documented default that still distinguishes unknown from a guessed platform.

#### Scenario: Mobile registration stores mobile_app
- **WHEN** a new customer completes registration from the mobile app with platform context `mobile_app`
- **THEN** the customer's stored registration source is `mobile_app`

#### Scenario: Web registration stores web_app
- **WHEN** a new customer completes registration from the web app with platform context `web_app`
- **THEN** the customer's stored registration source is `web_app`

### Requirement: Original registration source is immutable
After registration attribution is set for a customer, subsequent logins or usage on another platform MUST NOT change the original registration source. Current usage platform MUST be tracked separately from registration source.

#### Scenario: Later mobile use does not rewrite web registration
- **WHEN** a customer registered via `web_app` later logs in on the mobile app
- **THEN** registration source remains `web_app` and current usage platform reflects mobile

#### Scenario: Later web use does not rewrite mobile registration
- **WHEN** a customer registered via `mobile_app` later uses the web app
- **THEN** registration source remains `mobile_app`

### Requirement: Acquisition metadata can be stored once
The system SHALL allow storing optional referral source, UTM campaign fields, first device/OS/app version or browser info, and first activity timestamps when available at registration or first authenticated session. These acquisition fields MUST NOT require duplicating full wallet/order domain data into attribution storage.

#### Scenario: UTM captured on web signup
- **WHEN** a web registration includes documented UTM parameters
- **THEN** those UTM values are stored on the customer's registration attribution record

#### Scenario: Missing UTM still allows registration
- **WHEN** a registration omits UTM and referral fields
- **THEN** registration succeeds and attribution stores null/empty for those optional fields

### Requirement: Cross-platform usage stays one customer identity
A customer who uses both mobile and web MUST keep a single customer account. Analytics and attribution MUST key off that account identity rather than creating platform-specific duplicate users.

#### Scenario: Same account across platforms
- **WHEN** the same verified customer authenticates on web and later on mobile
- **THEN** both platforms attach activity to the same customer identity and registration attribution row
