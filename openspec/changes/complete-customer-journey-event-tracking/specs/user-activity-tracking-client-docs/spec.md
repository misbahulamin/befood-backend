# Spec Delta

## Purpose

Shared documentation and development contracts so Flutter, customer web, and backend keep one event catalog, privacy rules, and tracking checklist for BeFood product analytics.

## ADDED Requirements

### Requirement: Centralized event catalog documents every journey event
The system documentation MUST maintain a centralized event catalog listing event name, category, description, trigger condition, source screen, client or server owner, supported platforms, required/optional properties, privacy classification, implementation status, and test status.

#### Scenario: Package impression documented
- **WHEN** an implementer looks up `package_card_impression` in the catalog
- **THEN** the entry documents trigger rules (≥50% visible ≥1s), platforms, and allowlisted properties

### Requirement: Screen and feature inventory covers customer apps
Documentation MUST include a screen/feature inventory for Flutter native, Flutter Web customer app, and any remaining React customer surfaces so important screens and conversion buttons are not omitted from tracking.

#### Scenario: Inventory lists home and subscription screens
- **WHEN** an implementer reviews the inventory
- **THEN** home, package list/detail/menu, subscribe, wallet/recharge, meal management, test/guest meal, inbox, and profile screens are listed with tracking status

### Requirement: Event names stay synchronized across clients and backend
Flutter, customer web, and backend allowlists MUST use the same canonical event names. Renames MUST preserve backward compatibility via aliases or dual acceptance during migration.

#### Scenario: Shared name accepted everywhere
- **WHEN** Flutter emits `subscribe_started` and web emits `subscribe_started`
- **THEN** backend catalog accepts both without requiring divergent aliases for the same meaning

### Requirement: New features update catalog and tracking together
Project docs/rules MUST require that new customer-facing screens or conversion buttons update the event catalog and ship tracking in the same delivery, rather than catalog-only stubs.

#### Scenario: Catalog-only is not considered implemented
- **WHEN** an event exists only in catalog constants with no real call site or data-path verification
- **THEN** documentation marks it not implemented / not verified rather than complete
