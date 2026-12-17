# Spec Delta

## Purpose

Immutable original customer registration attribution that distinguishes first acquisition source from later usage platforms, including honest unknown/legacy labeling for historical customers.

## ADDED Requirements

### Requirement: Registration source is frozen at account materialization
The system SHALL persist an original registration source (`mobile_app`, `web_app`, or documented unknown/legacy) when a customer account is materialized and MUST NOT overwrite that original source when the customer later uses another platform.

#### Scenario: Mobile registration frozen
- **WHEN** a customer completes registration with mobile attribution evidence
- **THEN** original registration source is stored as `mobile_app` and remains unchanged after later web logins

#### Scenario: Cross-platform login does not rewrite source
- **WHEN** a customer originally registered on web later logs in from mobile
- **THEN** original registration source remains `web_app` while usage platform metrics may reflect mobile

### Requirement: Missing historical attribution is Unknown or Legacy
When reliable evidence of original registration source is unavailable for an existing customer, admin analytics MUST display `Unknown` or `Legacy` (documented enum). The system MUST NOT invent `mobile_app` or `web_app` without evidence.

#### Scenario: Legacy customer without attribution evidence
- **WHEN** an admin views analytics for a customer with no stored attribution evidence
- **THEN** registration source is shown as Unknown/Legacy rather than guessed platform

### Requirement: Pending registration captures attribution inputs
When registration starts with optional platform/attribution fields, the system SHALL retain those fields through verification and freeze them onto the materialized customer without expanding the required email/password field set for simplified registration.

#### Scenario: Attribution survives OTP verification
- **WHEN** registration starts with `registration_source=mobile_app` and verification completes
- **THEN** the materialized customer attribution is frozen as `mobile_app`
