# Spec Delta

## Purpose

Defines how maximum withdrawable balance is computed from recharge funds based on subscription status, meal-stop threshold, and finalized meal liability, with backend-authoritative amounts for all clients.

## ADDED Requirements

### Requirement: Active subscribers keep meal-stop withdraw floor
While a customer has an active meal subscription, maximum withdrawable balance MUST be `max(0, recharge_balance − meal_stop_threshold)` quantized to two decimal places. Commission balance MUST NOT contribute. Wallet reads and withdraw validation MUST use the same computation.

#### Scenario: Active subscriber cannot withdraw through meal-stop floor
- **WHEN** an active subscriber has recharge balance `700.00` and `meal_stop_threshold` `100.00`
- **THEN** `withdrawable_balance` is `600.00` and a withdraw request above `600.00` is rejected

### Requirement: Non-subscribers drop meal-stop floor but retain finalized liability
When a customer has no active subscription, maximum withdrawable MUST NOT subtract `meal_stop_threshold`. It MUST be `max(0, recharge_balance − finalized_meal_liability)` for past-cutoff still-`scheduled` deliveries priced like meal charging. Soft-skipped or delivered meals MUST NOT add liability.

#### Scenario: After cancel with no preserved liability
- **WHEN** a customer has no active subscription, no past-cutoff `scheduled` deliveries, and recharge balance `700.00`
- **THEN** `withdrawable_balance` equals `700.00` regardless of a positive `meal_stop_threshold`

#### Scenario: After cancel with preserved dinner liability
- **WHEN** a customer has no active subscription, recharge `700.00`, meal-stop `100.00`, and one past-cutoff `scheduled` dinner priced `80.00`
- **THEN** `withdrawable_balance` is `620.00` (not `600.00` and not `700.00`)

#### Scenario: Small balance still withdrawable when unsubscribed
- **WHEN** a customer has no active subscription, no finalized liability, and recharge balance `20.00`
- **THEN** `withdrawable_balance` is `20.00` and withdraw create may succeed if net payout after charge rules is greater than zero

### Requirement: Pending withdraw reservations are not double-counted
Pending withdraw requests that already reduced `recharge_balance` MUST be reflected only through that reduced balance. The system MUST NOT apply a second reservation layer when computing `withdrawable_balance`.

#### Scenario: Pending withdraw already reserved
- **WHEN** a customer with recharge `700.00` creates a pending withdraw of `200.00` that debits recharge immediately
- **THEN** subsequent `withdrawable_balance` is computed from the reduced recharge balance without subtracting the pending `200.00` again

### Requirement: Referral commission remains non-withdrawable
Commission balance MUST remain meal-spendable and MUST NOT be included in withdrawable balance or cash withdraw create. Meal-stop threshold MUST NOT be applied to commission. Existing commission credit, spend, and transfer rules MUST remain unchanged.

#### Scenario: Commission-only wallet cannot withdraw
- **WHEN** a customer has recharge balance `0.00` and commission balance `150.00`
- **THEN** `withdrawable_balance` is `0.00` and withdraw create is rejected

### Requirement: Clients treat backend withdrawable as authoritative
API responses that expose withdraw eligibility MUST include backend-computed `withdrawable_balance`. Clients MUST NOT recompute eligibility by hardcoding `balance − meal_stop_threshold` or similar local formulas.

#### Scenario: Wallet payload exposes canonical withdrawable
- **WHEN** a verified customer fetches their wallet after subscription cancel with finalized meal liability
- **THEN** the response includes `withdrawable_balance` equal to the shared backend computation for non-subscribers
