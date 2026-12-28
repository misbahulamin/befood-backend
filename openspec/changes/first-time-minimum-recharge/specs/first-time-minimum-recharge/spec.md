# Spec Delta

## Purpose

Defines first-time wallet recharge eligibility and the customer-effective minimum recharge amount derived from Admin Settings, including client messaging and concurrency-safe use of the onboarding floor.

## ADDED Requirements

### Requirement: First-time eligibility from completed recharges only
The system SHALL treat a customer as first-time for recharge minimums when their wallet has zero transactions with `type=recharge` and `status=completed`. Pending, failed (including admin-rejected), and cancelled recharges MUST NOT end first-time eligibility. Referral commission, refund, adjustment/cashback, and other non-recharge credits MUST NOT count as recharges.

#### Scenario: No completed recharge is first-time
- **WHEN** a customer has never had a completed recharge (including never recharged, or only pending/failed/cancelled rows)
- **THEN** `is_first_time_recharge` is true

#### Scenario: Completed recharge ends first-time
- **WHEN** a customer has at least one completed recharge
- **THEN** `is_first_time_recharge` is false

#### Scenario: Non-recharge credits do not end first-time
- **WHEN** a customer has completed referral commission, refund, or adjustment credits but no completed recharge
- **THEN** `is_first_time_recharge` remains true

#### Scenario: Legacy customers with history are returning
- **WHEN** an existing customer already has one or more completed recharges before this feature ships
- **THEN** they are treated as returning (`is_first_time_recharge` false) with no special migration flag required

### Requirement: Effective minimum uses Admin Settings dynamically
The system SHALL compute `effective_minimum_recharge_amount` from live Admin Settings: when first-time, use Subscription Minimum (`min_wallet_balance_to_order`); otherwise use regular Minimum Recharge Amount (`minimum_recharge_amount`). Amounts MUST NOT be hardcoded in validation or client contract payloads.

#### Scenario: First-time floor equals subscription minimum
- **GIVEN** Subscription Minimum is `500.00` and Minimum Recharge Amount is `1000.00`
- **WHEN** the customer is first-time
- **THEN** `effective_minimum_recharge_amount` is `500.00`

#### Scenario: Returning floor equals regular minimum
- **GIVEN** Subscription Minimum is `500.00` and Minimum Recharge Amount is `1000.00`
- **WHEN** the customer has a completed recharge
- **THEN** `effective_minimum_recharge_amount` is `1000.00`

#### Scenario: Admin threshold change applies to new requests
- **GIVEN** a first-time customer and Subscription Minimum is raised from `500.00` to `600.00`
- **WHEN** they submit a new recharge request
- **THEN** the effective minimum for that request is `600.00`

### Requirement: Concurrent abuse of first-time floor is prevented
The system SHALL prevent a customer from obtaining more than one successful completed recharge that used the first-time (below-regular) floor through concurrent requests or duplicate payment attempts.

#### Scenario: Second below-regular pending blocked while first-time pending exists
- **GIVEN** a first-time customer already has a pending recharge with amount below the regular Minimum Recharge Amount
- **WHEN** they submit another recharge below that regular minimum
- **THEN** the system rejects the new request without creating a second below-regular pending recharge

#### Scenario: After first completion, below-regular request rejected
- **GIVEN** a customer’s first recharge has been approved/completed
- **WHEN** they submit a new recharge below the current regular Minimum Recharge Amount
- **THEN** the system rejects with the regular-minimum error contract

### Requirement: Clients show effective minimum and bilingual first-time message
Customer web and mobile recharge screens MUST validate and display using `effective_minimum_recharge_amount`. When `is_first_time_recharge` is true, they MUST show the first-time information message in English and Bangla. After the first successful recharge, subsequent wallet loads MUST reflect the regular effective minimum without a hardcoded client switch.

#### Scenario: First-time info message
- **WHEN** `is_first_time_recharge` is true and effective minimum is the live Subscription Minimum (for example `500.00`)
- **THEN** the UI shows English `Get started with a minimum recharge of ৳{amount}.` and Bangla `মাত্র {amount} টাকা রিচার্জ করে বিফুডের সেবা শুরু করুন।` using the effective amount from the API

#### Scenario: Returning customer has no first-time banner
- **WHEN** `is_first_time_recharge` is false
- **THEN** the first-time information message is not shown and validation uses the regular effective minimum
