# Spec Delta

## ADDED Requirements

### Requirement: Admin customer history can include product analytics activity
In addition to domain-composed activity (orders, meal-offs, wallet), verified-admin customer history surfaces MUST support including allowlisted product-analytics timeline items for the same customer `public_id` (via the existing activity feed extension or a documented sibling endpoint). Product-analytics items MUST use real stored events only and MUST remain forbidden to non-admins.

#### Scenario: Activity feed shows product and domain events
- **WHEN** a verified admin requests customer activity after a registration analytics event and a wallet payment exist
- **THEN** both kinds of real events can appear in the documented admin activity surface without inventing missing events

#### Scenario: Product analytics still admin-only
- **WHEN** a non-admin requests the product-analytics-enriched customer activity surface
- **THEN** the system returns `401` or `403`
