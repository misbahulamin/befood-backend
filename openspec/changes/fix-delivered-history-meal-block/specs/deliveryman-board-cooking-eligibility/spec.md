# Spec Delta

## Purpose

Aligns the deliveryman To Deliver board with kitchen cooking eligibility by omitting low-balance meal-stop blocked pending stops, without erasing completed deliveries from history.

## ADDED Requirements

### Requirement: To Deliver board omits low-balance blocked scheduled stops
For `GET /user_management/deliveryman/deliveries/today-board/` with `status=scheduled` (To Deliver), the system SHALL omit customers with `meal_service_blocked_low_balance=true` from customer lists and related scheduled counts for the active meal period. Exclusion MUST use the meal-stop block flag, not a live wallet-balance comparison. Deliveryman payloads MUST continue to omit customer wallet balances.

#### Scenario: Blocked meal-on scheduled customer hidden; unblocked peer shown
- **WHEN** a Delivery Man’s assigned zone has two active-hierarchy customers with `scheduled` deliveries for the active meal period, and only one has `meal_service_blocked_low_balance=true`
- **THEN** the scheduled today-board includes only the unblocked customer and scheduled `total_count` equals `1`

#### Scenario: All scheduled zone customers blocked yields empty To Deliver period
- **WHEN** every scheduled delivery in the rider’s zone for the active meal period belongs to a low-balance meal-stop blocked customer
- **THEN** the scheduled today-board returns `total_count` `0` and empty location groups for that period (zone metadata and active period may still be present)

#### Scenario: Parity with kitchen cooking eligibility for pending stops
- **WHEN** kitchen today-order-details / today-meal-requirement omit a customer solely because `meal_service_blocked_low_balance=true`
- **THEN** the deliveryman scheduled today-board for the same service date and meal period MUST also omit that customer’s pending stop

### Requirement: Cooking-eligibility filter does not hide delivered rows
Low-balance meal-stop omission on the deliveryman board MUST apply only to pending (`scheduled`) stops. When the board is requested with `status=delivered`, or when summary/board queries include delivered statuses, completed rows MUST NOT be excluded solely because `meal_service_blocked_low_balance=true`.

#### Scenario: Delivered status query ignores meal-stop omit for completed rows
- **WHEN** a rider requests today-board with `status=delivered` and a completed stop’s customer is meal-stop blocked
- **THEN** that completed stop is still returned

#### Scenario: Mixed status scope keeps delivered, drops blocked scheduled
- **WHEN** a board or summary query includes both scheduled and delivered statuses for the active period
- **THEN** blocked customers’ `scheduled` stops are omitted
- **AND** blocked customers’ `delivered` stops remain included

### Requirement: Docs state status-aware meal-stop filtering
Deliveryman today-ops / zone-delivery docs SHALL state that low-balance meal-stop exclusion applies to To Deliver (`scheduled`) rows, while completed (`delivered`) history remains visible after meal-stop.

#### Scenario: Frontend doc distinguishes To Deliver vs Delivered
- **WHEN** an engineer reads deliveryman today-ops or zone-based delivery board documentation
- **THEN** the doc states that meal-stop blocked customers are omitted from To Deliver but completed deliveries remain on Delivered history
