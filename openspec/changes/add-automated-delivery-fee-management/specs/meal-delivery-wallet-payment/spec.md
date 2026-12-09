# Spec Delta

## ADDED Requirements

### Requirement: Per-meal delivery fee may accompany delivered meal charge
When the customer’s active subscription delivery fee method is `per_meal`, a successful delivered-meal wallet charge MUST also create an idempotent per-meal delivery-fee debit using the configured amount, without changing the meal-payment amount rules for the slot final price.

#### Scenario: Per-meal subscriber charged meal and fee
- **WHEN** a `per_meal` subscriber’s delivery is marked delivered with sufficient balance for meal price plus per-meal fee
- **THEN** the meal-payment debit equals the published slot final meal price and a separate per-meal delivery-fee debit is recorded for that delivery

#### Scenario: Monthly subscriber meal charge unchanged
- **WHEN** a `monthly` subscriber’s delivery is marked delivered
- **THEN** only the meal-payment debit for the slot final price is created and no per-meal delivery fee is charged
