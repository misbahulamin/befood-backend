# Spec Delta

## ADDED Requirements

### Requirement: Recharge requests enforce customer-effective minimum
The system SHALL reject new customer recharge requests when `amount` is strictly below the customer’s current effective minimum recharge amount (first-time Subscription Minimum, otherwise regular Minimum Recharge Amount). Acceptance MUST use Decimal comparison at the funding service for every provider recharge method. The error MUST use the existing below-minimum contract and MUST report the effective minimum applied to that request.

#### Scenario: First-time accepted at subscription minimum
- **GIVEN** Subscription Minimum `500.00`, regular Minimum Recharge Amount `1000.00`, and the customer is first-time
- **WHEN** they request a provider recharge of `500.00`
- **THEN** the system creates a pending recharge

#### Scenario: First-time rejected below subscription minimum
- **GIVEN** the same thresholds and a first-time customer
- **WHEN** they request a recharge of `499.99`
- **THEN** the system rejects with `RECHARGE_BELOW_MINIMUM` and the reported minimum is `500.00`

#### Scenario: Returning customer rejected below regular minimum
- **GIVEN** regular Minimum Recharge Amount `1000.00` and the customer has a completed recharge
- **WHEN** they request a recharge of `999.99`
- **THEN** the system rejects with `RECHARGE_BELOW_MINIMUM` and the reported minimum is `1000.00`

#### Scenario: Returning customer accepted at regular minimum
- **GIVEN** regular Minimum Recharge Amount `1000.00` and a returning customer
- **WHEN** they request a recharge of `1000.00`
- **THEN** the system creates a pending recharge

#### Scenario: Pending rows unaffected by later setting or status changes
- **GIVEN** a pending recharge that was valid under the effective minimum at request time
- **WHEN** admin later changes thresholds or rejects/fails that pending row
- **THEN** the pending row is not retroactively rewritten by the minimum rule; only new requests are revalidated
