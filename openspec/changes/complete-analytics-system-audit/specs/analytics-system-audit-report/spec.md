# Spec Delta

## Purpose

Defines the durable audit-report contract for verifying BeFood’s claimed-complete User Activity Tracking & Product Analytics system, including status taxonomy, evidence rules, and mapping to the original 44 OpenSpec tasks.

## ADDED Requirements

### Requirement: Status taxonomy for every verified item
The audit report SHALL assign exactly one status—PASS, PARTIAL, FAIL, or NOT VERIFIED—to each Backend checklist item, Admin Panel check, Flutter check, Customer Web check, Integration scenario, and each of the original 44 OpenSpec tasks.

#### Scenario: Feature fully proven by code and evidence
- **GIVEN** implementation exists across the required layers and automated or static verification confirms correct behavior
- **WHEN** the auditor records the item
- **THEN** the report MUST mark the item PASS

#### Scenario: Partial implementation detected
- **GIVEN** some required pieces exist but end-to-end behavior, wiring, or tests are incomplete
- **WHEN** the auditor records the item
- **THEN** the report MUST mark the item PARTIAL and MUST state what is missing

#### Scenario: Missing or broken behavior
- **GIVEN** required behavior is absent, mocked, disconnected from backend, or contradicts the product-analytics contract
- **WHEN** the auditor records the item
- **THEN** the report MUST mark the item FAIL

#### Scenario: Environment prevents verification
- **GIVEN** required tooling, devices, credentials, or production-safe access are unavailable
- **WHEN** the auditor cannot complete verification without mutating production
- **THEN** the report MUST mark the item NOT VERIFIED and MUST state the blocker

### Requirement: Checklist completion is not sufficient evidence
The audit report MUST NOT mark an item PASS solely because OpenSpec task checkboxes or documentation claim completion.

#### Scenario: Checkbox complete but code incomplete
- **GIVEN** `user-activity-tracking-analytics` tasks.md shows a task checked
- **AND** code inspection or tests show missing or incorrect behavior
- **WHEN** the auditor evaluates that task
- **THEN** the report MUST NOT use PASS and MUST prefer FAIL or PARTIAL based on evidence

### Requirement: Summary table by area
The audit report SHALL include a summary table with columns Area, Total Tasks, Passed, Partial, Failed, and Not Verified for at least Backend, Admin Panel, Flutter App, Web App, and Integration.

#### Scenario: Area rollup present
- **WHEN** the final report is produced
- **THEN** each area row MUST contain numeric counts that sum to that area’s Total Tasks

### Requirement: Failure and partial remediation detail
For every FAIL or PARTIAL item, the audit report SHALL document the problem, affected repository, file path and location, root cause, recommended fix, and which test (if any) exposed it.

#### Scenario: Failed item includes actionable detail
- **GIVEN** an item is marked FAIL or PARTIAL
- **WHEN** the report section for that item is written
- **THEN** it MUST include problem, repository, path/location, why, how to fix, and related test evidence or an explicit statement that no test covered it

### Requirement: Mapping to the original 44 OpenSpec tasks
The audit report SHALL list all 44 tasks from `user-activity-tracking-analytics` with the verification status assigned during this audit.

#### Scenario: Full task remapping
- **WHEN** the final report is produced
- **THEN** every task from sections 1–14 of the original tasks.md MUST appear with a status of PASS, PARTIAL, FAIL, or NOT VERIFIED

### Requirement: Read-only audit boundary
The audit process SHALL NOT modify application code, migrations, production databases, or production services as part of producing the report.

#### Scenario: Deliverable is report-only
- **WHEN** this change’s apply phase completes
- **THEN** the only intentional writes MUST be audit planning/report artifacts under the OpenSpec change (and optional report docs path), not product feature code
