# Spec Delta

## Purpose

Provides an explicit, auditable ops path to assign `delivery_fee_method=monthly` to active legacy subscriptions that still have a blank method, without mutating unrelated subscription or wallet state.

## ADDED Requirements

### Requirement: Ops can assign monthly method to active blank-method subscriptions
The system SHALL provide an operator-run assignment operation that sets `delivery_fee_method` to `monthly` only for subscriptions that are `active` and whose delivery fee method is blank, null, or empty.

#### Scenario: Blank active subscription becomes monthly
- **WHEN** an operator runs the assignment write mode against an active subscription with no delivery fee method
- **THEN** that subscription stores `delivery_fee_method=monthly`

#### Scenario: Already monthly subscription unchanged
- **WHEN** an operator runs the assignment against an active subscription already set to `monthly`
- **THEN** the system MUST NOT rewrite that row as part of the assignment target set

### Requirement: Existing per_meal methods are not overwritten
The assignment operation MUST NOT change subscriptions whose stored delivery fee method is `per_meal`.

#### Scenario: Per-meal active subscription excluded
- **WHEN** an active subscription has `delivery_fee_method=per_meal`
- **THEN** the assignment MUST leave that method unchanged

### Requirement: Only delivery_fee_method may be mutated
The assignment operation MUST NOT modify meal preference, quantity, fee amount snapshots, rule-code snapshots, pricing snapshots, wallet balances, or create delivery-fee payment rows.

#### Scenario: Write mode touches only the method field
- **WHEN** the assignment write mode updates eligible subscriptions
- **THEN** only `delivery_fee_method` (and normal ORM `updated_at` if the persistence layer updates it automatically) changes, and no wallet debit or payment record is created

### Requirement: Dry-run reports without writing
The assignment operation MUST support a dry-run mode that reports how many subscriptions would be updated, broken down at least by target vs skipped categories, without persisting method changes.

#### Scenario: Dry-run leaves database unchanged
- **WHEN** an operator runs dry-run against a database that has eligible blank active subscriptions
- **THEN** the system reports the would-update count and MUST NOT persist any `delivery_fee_method` change

### Requirement: Non-active subscriptions are excluded
The assignment operation MUST NOT set delivery fee methods on cancelled, paused, or otherwise non-active subscriptions.

#### Scenario: Cancelled blank subscription excluded
- **WHEN** a cancelled subscription has a blank delivery fee method
- **THEN** the assignment MUST leave that subscription unchanged

### Requirement: Billing cron still does not invent methods
Automated monthly delivery-fee billing MUST continue to skip subscriptions that lack a stored method; this assignment capability is the only intentional path that fills blank methods for eligible actives.

#### Scenario: Blank method still skipped by automation until assigned
- **WHEN** an active subscription still has a blank delivery fee method and automated monthly billing runs
- **THEN** automation MUST NOT guess a method and MUST NOT charge that customer solely because other actives were assigned
