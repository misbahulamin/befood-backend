# Spec Delta

## Purpose

Defines admin-managed global delivery fee methods, amounts, Both pricing tiers, billing window, wallet eligibility floors, and retry settings used by subscribe estimates and automated billing.

## ADDED Requirements

### Requirement: Admin can configure delivery fee methods
The system SHALL persist global delivery fee settings with independently enableable `per_meal` and `monthly` methods, including per-meal fee amount and monthly lunch/dinner amounts in BDT.

#### Scenario: Both methods enabled
- **WHEN** an authorized admin enables per-meal and monthly methods with valid amounts
- **THEN** the settings save successfully and both methods are marked available for new subscriptions

#### Scenario: Disabled method is unavailable for new subscriptions
- **WHEN** an authorized admin disables the monthly method
- **THEN** new subscription estimate and create flows MUST NOT offer monthly as a selectable method

### Requirement: Admin can manage Both pricing tiers
The system SHALL allow authorized admins to create, update, activate, deactivate, and delete Both monthly pricing tiers defined by non-overlapping subscriber-count ranges and a fee amount in BDT.

#### Scenario: Non-overlapping tiers save
- **WHEN** an admin saves tiers for ranges 1–2, 3–4, and 5+ with distinct fees
- **THEN** the configuration is accepted and tiers are available to the pricing engine

#### Scenario: Overlapping ranges rejected
- **WHEN** an admin attempts to save two active tiers whose subscriber ranges overlap
- **THEN** the system rejects the save with a validation error and leaves prior tiers unchanged

### Requirement: Admin can configure automated billing schedule
The system SHALL store billing start day-of-month, end day-of-month, minimum wallet balance for monthly fee attempts, automated billing enable flag, retry delay after recharge, and billing timezone (default Asia/Dhaka).

#### Scenario: Default billing window
- **WHEN** settings are initialized without custom values
- **THEN** billing start is day 5, billing end is day 15, minimum wallet balance is 400.00 BDT, timezone is Asia/Dhaka, and automation may be enabled by admin

#### Scenario: Invalid billing window rejected
- **WHEN** an admin sets billing end day earlier than billing start day
- **THEN** the system rejects the configuration with a validation error

### Requirement: Existing subscriptions keep their method when global method is disabled
The system MUST NOT rewrite an existing subscription’s stored delivery fee method when a global method is later disabled; only new subscriptions are affected by availability.

#### Scenario: Monthly disabled after subscribe
- **WHEN** a customer already has monthly method on an active subscription and admin disables monthly globally
- **THEN** that subscription continues to be billed under monthly rules until the subscription’s method is changed through supported modification flows
