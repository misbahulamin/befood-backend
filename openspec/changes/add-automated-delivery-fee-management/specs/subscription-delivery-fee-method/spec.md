# Spec Delta

## Purpose

Lets customers choose an enabled delivery fee method at subscription time, persists that choice with pricing snapshots, and returns backend-priced estimates for lunch, dinner, and both.

## ADDED Requirements

### Requirement: Subscription create requires an enabled delivery fee method
When at least one delivery fee method is enabled, the system SHALL require new subscriptions to include a selected method that is currently enabled, and MUST persist that method with the subscription.

#### Scenario: Per-meal method saved on subscribe
- **WHEN** a customer confirms a subscription with `delivery_fee_method=per_meal` while per-meal is enabled
- **THEN** the active subscription stores `per_meal` and a snapshot of the applicable per-meal fee amount

#### Scenario: Disabled method rejected
- **WHEN** a customer submits `delivery_fee_method=monthly` while monthly is globally disabled
- **THEN** the system rejects the request with a validation error and does not create the subscription

### Requirement: Estimate API returns method options and priced amounts
The system SHALL provide an authenticated estimate/quote response listing enabled methods with display amounts for the customer’s meal period and, for monthly Both, the current sub-location active-subscriber count and matched tier fee.

#### Scenario: Monthly Both estimate uses subscriber count
- **WHEN** a customer with a valid sub-location requests an estimate for meal period `both` and monthly method
- **THEN** the response includes the current active-subscriber count for that sub-location, the matched tier fee, and a notice that final billing may use the count at billing time

#### Scenario: Missing sub-location blocks monthly Both estimate amount
- **WHEN** a customer without a valid assigned sub-location requests a monthly Both estimate
- **THEN** the response MUST NOT invent a tier fee and MUST indicate that administrative review or location assignment is required

### Requirement: Legacy subscriptions without a method are not auto-assigned
The system MUST NOT silently assign `per_meal` or `monthly` to subscriptions that lack a stored delivery fee method.

#### Scenario: Legacy subscription excluded from automatic monthly billing
- **WHEN** an active subscription has no delivery fee method stored
- **THEN** automated monthly billing MUST skip that customer and mark the case for administrative review rather than guessing a method

### Requirement: Subscription modification updates fee method under existing rules
When a customer or admin changes subscription meal period or delivery fee method through supported modification flows, the system SHALL update the stored method and fee snapshot according to current enabled configuration and existing subscription modification eligibility rules.

#### Scenario: Lunch monthly to Both monthly
- **WHEN** an eligible customer changes meal period from lunch to both while keeping monthly method
- **THEN** subsequent monthly billing uses Both subscriber-count tiers and the updated meal-period snapshot
