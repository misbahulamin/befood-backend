# Spec Delta

## ADDED Requirements

### Requirement: Admin Settings exposes maximum meal-block duration
The Admin Frontend Settings page MUST let a verified admin view and update `max_meal_block_days` through the existing order-wallet settings API. The control MUST be a day count, not a BDT amount, and MUST show the stored value. Only a verified admin session MAY load or save it.

#### Scenario: Admin saves a new duration
- **WHEN** a verified admin sets the maximum meal-block duration to 60 days and saves
- **THEN** the client sends that integer on the order-wallet settings update and shows 60 after success

#### Scenario: Zero days is not saved
- **WHEN** a verified admin enters 0 days
- **THEN** the UI does not leave a stored maximum of 0
