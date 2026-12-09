# Spec Delta

## ADDED Requirements

### Requirement: Admin can set maximum meal-block days
The order-wallet settings singleton MUST store `max_meal_block_days` as an integer of at least 1, default 45. A verified admin MUST be able to read and update it. The field MUST NOT be part of the monetary threshold ordering rule. Customers are not required to receive it. A non-integer or value below 1 MUST be rejected without changing the stored value.

#### Scenario: Default on first load
- **WHEN** order wallet settings are created and no maximum meal-block days was stored
- **THEN** `max_meal_block_days` is 45

#### Scenario: Admin updates the duration
- **WHEN** a verified admin sets `max_meal_block_days` to 30
- **THEN** a later long meal-block evaluation uses 30

#### Scenario: Invalid duration is rejected
- **WHEN** a client submits 0 or a negative number for `max_meal_block_days`
- **THEN** the update is rejected and the stored value is unchanged

#### Scenario: Money threshold order is unchanged
- **WHEN** an admin updates only `max_meal_block_days` and the three money thresholds remain correctly ordered
- **THEN** the save succeeds
