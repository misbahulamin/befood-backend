# Spec Delta

## ADDED Requirements

### Requirement: Wallet history distinguishes delivery fee debits
Customer wallet transaction list and detail responses MUST distinguish monthly delivery-fee debits and per-meal delivery-fee debits from meal-delivery `payment` debits, and MUST expose enough structured context for clients to render billing month or delivery references without undocumented parsing.

#### Scenario: Monthly delivery fee appears distinctly
- **WHEN** a verified customer lists wallet transactions after a successful monthly delivery-fee debit for December 2026
- **THEN** that debit is identifiable as a monthly delivery fee with billing-period context and is not presented as a meal-delivery payment

#### Scenario: Per-meal delivery fee appears distinctly
- **WHEN** a verified customer lists wallet transactions after a per-meal delivery fee debit attached to a delivered meal
- **THEN** that debit is identifiable as a per-meal delivery fee with delivery reference and is distinct from the meal payment amount
