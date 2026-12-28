# Spec Delta

## ADDED Requirements

### Requirement: Admin composed activity can include product analytics journey
The system SHALL allow verified admins to access product-analytics journey timeline and summary data for a customer alongside existing domain order/meal/meal-off/wallet history surfaces. Product analytics entries MUST come from persisted analytics events and MUST NOT invent events that did not occur. Domain history endpoints keep their existing contracts.

#### Scenario: Customer detail exposes product analytics with domain history
- **WHEN** a verified admin opens a customer detail Activity/Analytics area for a customer with both wallet history and product analytics events
- **THEN** the admin can access domain history and product journey timeline without one replacing the other

#### Scenario: Product analytics absence does not break domain history
- **WHEN** a customer has domain wallet/order history but no product analytics events yet
- **THEN** domain history endpoints continue to work and product timeline returns an empty page
