# Spec Delta

## ADDED Requirements

### Requirement: Wallet summary exposes first-time recharge fields
The customer wallet summary MUST include read-only `is_first_time_recharge` (boolean) and `effective_minimum_recharge_amount` (decimal string, two fractional digits). Existing `minimum_recharge_amount` MUST continue to expose the admin regular Minimum Recharge Amount. Customers MUST NOT be able to modify these fields.

#### Scenario: First-time wallet summary
- **GIVEN** Subscription Minimum `500.00`, regular Minimum Recharge Amount `1000.00`, and no completed recharge
- **WHEN** the customer retrieves their wallet summary
- **THEN** the response includes `is_first_time_recharge=true`, `effective_minimum_recharge_amount="500.00"`, and `minimum_recharge_amount="1000.00"`

#### Scenario: Returning wallet summary
- **GIVEN** the same admin thresholds and at least one completed recharge
- **WHEN** the customer retrieves their wallet summary
- **THEN** the response includes `is_first_time_recharge=false` and `effective_minimum_recharge_amount="1000.00"`

#### Scenario: Summary updates after first approval
- **GIVEN** a first-time customer whose pending recharge is approved to completed
- **WHEN** they retrieve wallet summary again
- **THEN** `is_first_time_recharge` is false and `effective_minimum_recharge_amount` equals the current regular Minimum Recharge Amount
