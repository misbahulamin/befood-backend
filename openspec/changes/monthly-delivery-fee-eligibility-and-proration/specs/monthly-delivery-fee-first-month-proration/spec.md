# Spec Delta

## Purpose

Applies calendar-day pro-rata to the first monthly delivery-fee charge for a customer’s first-ever BeFood subscription that uses the monthly delivery-fee method, without changing per-meal fees or returning-subscriber full monthly pricing.

## ADDED Requirements

### Requirement: First-time monthly subscribers are charged a pro-rated first-month fee
When automatic monthly delivery-fee billing charges a first-time subscriber whose subscription uses the monthly delivery-fee method, the system MUST compute the debit amount as full monthly fee divided by the number of calendar days in the billing month, multiplied by remaining billable days from the subscription start date through the last day of that month inclusive.

#### Scenario: Mid-month first subscription in a 31-day month
- **GIVEN** the customer’s first-ever subscription starts on 12 December
- **AND** the delivery fee method is monthly
- **AND** the full monthly delivery fee resolved by existing pricing is 310.00
- **AND** December has 31 days
- **WHEN** automatic monthly billing successfully deducts the December fee
- **THEN** the deducted amount MUST be 200.00 (10.00 daily × 20 billable days from 12–31 December)

#### Scenario: Subscription starts on the first day of the month
- **GIVEN** the customer’s first-ever monthly subscription starts on 1 December in a 31-day month
- **WHEN** automatic monthly billing successfully deducts the December fee
- **THEN** the deducted amount MUST equal the full monthly fee (31 billable days)

#### Scenario: Subscription starts on the last day of the month
- **GIVEN** the customer’s first-ever monthly subscription starts on 31 December in a 31-day month
- **WHEN** automatic monthly billing successfully deducts the December fee
- **THEN** the deducted amount MUST equal one daily fee (1 billable day)

### Requirement: Pro-rata uses real calendar day counts per month
Remaining billable days and the divisor for daily fee MUST use the actual number of days in the billing calendar month (including 28/29 for February and 30/31 for other months).

#### Scenario: February leap and non-leap months
- **GIVEN** a first-time monthly subscriber starts mid-February
- **WHEN** the system computes the February pro-rata fee
- **THEN** the daily divisor MUST be 29 in a leap year February and 28 in a non-leap February

### Requirement: Full monthly fee still comes from existing pricing rules
Before applying pro-rata, the system MUST resolve the full monthly delivery fee using the existing meal-period and sub-location subscriber-count pricing path (including Both tiers and lunch/dinner configured amounts) and MUST NOT hardcode fee amounts.

#### Scenario: Both-tier full fee then pro-rata
- **GIVEN** existing Both-tier pricing resolves a full monthly fee of 300.00 for the customer
- **AND** the customer is a first-time monthly subscriber with 10 remaining billable days in a 30-day month
- **WHEN** automatic monthly billing prices the fee
- **THEN** the system MUST use 300.00 as the full monthly fee and pro-rate to 100.00

### Requirement: First-time means no prior successfully activated subscription history
A customer MUST be treated as first-time only when they have never previously had a successfully activated BeFood subscription. Prior cancelled or expired subscriptions disqualify first-time proration. Starting a new subscription in the current month alone is insufficient. First-time proration MUST apply at most once per customer lifetime.

#### Scenario: Returning subscriber after cancel
- **GIVEN** the customer previously had a successfully activated subscription that later cancelled
- **AND** the customer activates a new monthly subscription in December
- **WHEN** automatic monthly billing prices December
- **THEN** the system MUST charge the full monthly fee without first-time proration

#### Scenario: Same-month package change is not a second first-time proration
- **GIVEN** the customer already received or became eligible for first-time monthly proration on their first activation
- **AND** the customer changes package or creates another subscription row in the same month
- **WHEN** automatic monthly billing prices that month
- **THEN** the system MUST NOT apply first-time proration a second time

### Requirement: Per-meal method never receives monthly proration
First-time monthly proration MUST NOT apply when the subscription delivery fee method is per-meal.

#### Scenario: First-time per-meal subscriber
- **GIVEN** the customer’s first-ever subscription uses per-meal delivery fee
- **WHEN** delivery fees are charged for meals
- **THEN** the system MUST use existing per-meal fee logic and MUST NOT apply monthly remaining-days proration

### Requirement: Proration metadata is retained on successful billing
When first-time proration is applied to a successful monthly debit, the billing record and/or linked wallet transaction metadata MUST retain enough audit fields to reconstruct the calculation (at least full monthly fee, subscription start date, days in month, remaining billable days, daily fee, and that proration was applied).

#### Scenario: Paid record shows proration snapshot
- **GIVEN** a first-time monthly subscriber is successfully charged a pro-rated December fee
- **WHEN** the paid billing record is inspected
- **THEN** the stored snapshot or metadata MUST indicate proration applied and include the full fee and billable-day inputs used
