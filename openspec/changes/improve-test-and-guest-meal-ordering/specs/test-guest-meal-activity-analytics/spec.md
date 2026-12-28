# Spec Delta

## Purpose

Aligns Test Meal and Guest Meal funnel analytics with the new confirm, address-completion, cancellation, quota, and history behaviors while reusing existing catalog event names when equivalent.

## ADDED Requirements

### Requirement: Separate confirmation and address-completion events

The system MUST track Test Meal order confirmation separately from address-completion requirement and address completion. Confirmation and address completion MUST NOT be counted as a single event. Successful confirmation, cancellation, and refund outcomes MUST be emitted only after backend success.

#### Scenario: Confirm emits confirmation event

- **WHEN** a Test Meal order is successfully confirmed on the backend
- **THEN** a confirmation analytics event is recorded (catalog name `test_meal_order_confirmed` or the existing equivalent completion event documented as the canonical mapping)

#### Scenario: Address screen emits pending event

- **WHEN** the customer is routed to mandatory address completion after confirm
- **THEN** an address-completion-required / address-pending event is recorded separately from confirmation

#### Scenario: Address assigned emits completed event

- **WHEN** an address is successfully assigned to the confirmed Test Meal
- **THEN** an address-completed event is recorded for that order

### Requirement: Cancellation and quota analytics

The system MUST track Test Meal cancellation, cancellation-deadline-reached (client or server deny path), quota reached, history viewed, and Guest Meal cancel / cancel-failed / refund-completed events per the project analytics catalog. New duplicate names MUST NOT be invented when an equivalent catalog event already exists; deltas MUST document the mapping.

#### Scenario: Successful guest meal cancel tracks refund completion

- **WHEN** a Guest Meal cancel completes with a wallet refund
- **THEN** cancel and refund-completed analytics are recorded after backend success

#### Scenario: Quota exhausted navigation tracked

- **WHEN** the customer opens Test Meal history because quota is exhausted
- **THEN** a quota-reached and/or history-viewed event is recorded according to the catalog mapping

### Requirement: Selection funnel events for Test Meal

Client instrumentation MUST cover Test Meal screen viewed, package selected, date selected, period selected, menu viewed, and order started, using catalog-approved names and properties.

#### Scenario: Package selection tracked

- **WHEN** the customer selects a package on the Test Meal order screen
- **THEN** a package-selected analytics event is emitted with the package identifier property allowed by the catalog
