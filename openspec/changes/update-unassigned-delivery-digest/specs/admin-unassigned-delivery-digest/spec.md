# Spec Delta

## Purpose

Notify verified admins, once per lunch and once per dinner after each meal-off deadline plus five minutes, with a deduped digest of customers who still lack an operational delivery sub-location—covering active subscribers and Test Meal users—and deep-link each name into the Admin Customer assignment UI.

## ADDED Requirements

### Requirement: Digest gates on meal-off deadline plus five minutes

The system SHALL execute the unassigned-delivery digest for a meal period only when the current time in the MealOffSettings timezone is at or after that period’s configured meal-off deadline plus five minutes for the business service date. Lunch and dinner MUST be gated independently. Hardcoded wall-clock send times MUST NOT be used as the source of truth.

#### Scenario: Lunch digest becomes due five minutes after lunch cutoff

- **WHEN** MealOffSettings define a lunch meal-off deadline for business date D and local time reaches that deadline plus five minutes
- **THEN** the lunch unassigned-delivery digest pass becomes eligible to run for service date D

#### Scenario: Dinner digest becomes due five minutes after dinner cutoff

- **WHEN** MealOffSettings define a dinner meal-off deadline for business date D and local time reaches that deadline plus five minutes
- **THEN** the dinner unassigned-delivery digest pass becomes eligible to run for service date D

#### Scenario: Before gate the pass does not send

- **WHEN** a digest pass is invoked for a meal period before that period’s deadline plus five minutes
- **THEN** the system MUST NOT send digest email for that period and MUST complete successfully as a skipped-before-gate run

#### Scenario: Meal-off setting change moves the gate

- **WHEN** an admin updates lunch or dinner meal-off time in MealOffSettings
- **THEN** subsequent digest gating MUST use the updated deadline plus five minutes without requiring a code change

### Requirement: One successful digest send per service date and meal period

The system MUST send at most one non-dry-run unassigned-delivery digest email per pair of business service date and meal period (`lunch` or `dinner`). Retries, overlapping cron ticks, and process restarts MUST NOT produce a second successful send for an already completed pair.

#### Scenario: Second tick after successful send is a no-op

- **WHEN** a lunch digest for service date D has already completed successfully
- **THEN** a later non-force invocation for the same date and lunch MUST NOT send another digest email

#### Scenario: Lunch and dinner tracked separately

- **WHEN** the lunch digest for service date D has completed and dinner’s gate is due
- **THEN** the dinner digest for D MAY still send independently of the lunch completion state

### Requirement: Active subscribers without sub-location are included

The system SHALL include customers who have an active meal subscription and whose customer profile has no delivery sub-location. A mirrored delivery location alone MUST NOT count as assigned. Cancelled subscriptions MUST NOT qualify a customer under this category alone.

#### Scenario: Active subscriber missing sub-location is included

- **WHEN** a customer has an active subscription and `delivery_sub_location` is null
- **THEN** that customer appears in the digest candidate list as an active subscriber

#### Scenario: Assigned subscriber is excluded

- **WHEN** a customer has an active subscription and a delivery sub-location is assigned
- **THEN** that customer MUST NOT appear in the digest candidate list

#### Scenario: Cancelled subscription alone does not include

- **WHEN** a customer’s only subscription is cancelled and they do not qualify under Test Meal rules
- **THEN** that customer MUST NOT appear in the digest candidate list

### Requirement: Test Meal users without sub-location are included

The system SHALL include customers who lack a delivery sub-location and who either (a) have at least one Test Meal order in a status that counts toward existing Test Meal lifetime quota, or (b) are currently eligible to order a Test Meal according to the existing Test Meal eligibility rules (not an active subscriber and remaining lifetime quota greater than zero). Active subscription MUST NOT be required for Test Meal inclusion.

#### Scenario: Customer with counting Test Meal order and null sub-location is included

- **WHEN** a customer has a quota-counting Test Meal order and `delivery_sub_location` is null
- **THEN** that customer appears in the digest candidate list as a Test Meal user

#### Scenario: Currently eligible Test Meal customer with null sub-location is included

- **WHEN** a customer is eligible under existing Test Meal eligibility and `delivery_sub_location` is null
- **THEN** that customer appears in the digest candidate list as a Test Meal user

#### Scenario: Ineligible Test Meal customer without counting order is excluded

- **WHEN** a customer is not Test Meal eligible, has no quota-counting Test Meal order, and is not an active unassigned subscriber
- **THEN** that customer MUST NOT appear in the digest candidate list

#### Scenario: Assigned Test Meal customer is excluded

- **WHEN** a customer would otherwise qualify as a Test Meal user but has a delivery sub-location assigned
- **THEN** that customer MUST NOT appear in the digest candidate list

### Requirement: Duplicate customers appear once

When the same customer qualifies as both an active subscriber and a Test Meal user, the digest MUST list that customer at most once. Preference for user-type label MUST be Active Subscriber when both apply.

#### Scenario: Dual-qualified customer is listed once

- **WHEN** a customer has an active subscription, also has Test Meal history or eligibility, and `delivery_sub_location` is null
- **THEN** the digest contains exactly one row for that customer labeled as Active Subscriber

### Requirement: Empty digest skips email

When a due digest pass finds zero qualifying customers, the system MUST NOT send email. The pass MUST complete successfully and record completion so the same service date and meal period is not retried as a send.

#### Scenario: No qualifying customers

- **WHEN** a due non-dry-run digest pass finds zero candidates
- **THEN** no digest email is sent and the pass is marked complete for that service date and meal period

#### Scenario: Non-empty digest still sends

- **WHEN** a due non-dry-run digest pass finds one or more candidates and at least one verified admin recipient exists
- **THEN** those recipients receive the structured unassigned-delivery digest email

### Requirement: Admin digest email includes enriched columns and clickable names

On each successful non-dry-run send, the system SHALL email verified admin recipients using the existing funding-admin recipient resolution. Each customer row MUST include display name as an absolute frontend deep link, user type (`Active Subscriber` or `Test Meal`), relevant meal period for the pass (`lunch` or `dinner`), delivery zone status, sub-location status, phone, and email (or N/A placeholders). Deep links MUST use configured `FRONTEND_URL` (not a hardcoded host) and target Admin Customer detail for that customer’s public id with a delivery-assignment tab selector. Links MUST NOT grant authorization by themselves.

#### Scenario: Row includes clickable name and type

- **WHEN** a digest email is composed for an unassigned active subscriber
- **THEN** the HTML body includes the customer display name as a hyperlink to `{FRONTEND_URL}/admin/customers/{public_id}` with a delivery-assignment tab query, and shows user type Active Subscriber for the pass meal period

#### Scenario: Test Meal row labeled correctly

- **WHEN** a digest email includes a Test Meal-only customer
- **THEN** that row’s user type is Test Meal and the name link uses the same customer public-id deep-link pattern

#### Scenario: Missing contact fields use placeholders

- **WHEN** a listed customer has no phone and/or no email
- **THEN** the row still appears with N/A (or equivalent) placeholders for missing fields

#### Scenario: Digest email omits secrets

- **WHEN** the digest email is composed
- **THEN** the body MUST NOT include authentication tokens, passwords, or wallet ledger internals

### Requirement: Dry-run does not send or complete the ledger

A dry-run digest invocation MUST report candidate counts without sending email and MUST NOT mark the service date and meal period as successfully sent.

#### Scenario: Dry-run before or after gate

- **WHEN** an operator runs the digest command with dry-run for a meal period
- **THEN** no email is sent and a later non-dry-run due pass for the same date and period MAY still send
