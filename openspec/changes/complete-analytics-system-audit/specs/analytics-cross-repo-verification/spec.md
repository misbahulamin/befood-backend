# Spec Delta

## Purpose

Defines how BeFood must verify product-analytics behavior across Backend, Admin Panel, Customer Web, and Flutter so disconnected UI, mock data, and incomplete data flows are detected before remediation.

## ADDED Requirements

### Requirement: Full-stack data-flow verification
Verification SHALL trace each claimed analytics feature from persistence or emit source through API (when applicable) to the consuming Admin, Web, or Flutter client.

#### Scenario: Connected admin dashboard metric
- **GIVEN** an Admin User Analytics KPI or chart
- **WHEN** verification inspects its data source
- **THEN** the auditor MUST confirm it calls a real Backend analytics API and MUST NOT treat fixture-only render tests as production wiring proof

#### Scenario: UI without backend connection
- **GIVEN** an analytics UI surface exists
- **AND** no corresponding Backend endpoint consumption or persistence path is found
- **WHEN** the auditor evaluates completeness
- **THEN** the item MUST be marked FAIL or PARTIAL as Incomplete/disconnected

### Requirement: Mock and hardcoded analytics detection
Verification SHALL identify mock success responses, hardcoded KPI/chart values, and fake analytics payloads used as if they were live product data.

#### Scenario: Hardcoded dashboard values found
- **GIVEN** Admin or client analytics code contains hardcoded metric values presented as live results
- **WHEN** the auditor reviews that surface
- **THEN** the finding MUST be recorded as FAIL or PARTIAL and MUST cite the file path

### Requirement: Backend foundation and attribution coverage
Verification SHALL evaluate analytics app registration, models/migrations/constraints, attribution immutability, pending copy-on-verify, and mobile vs web source distinction.

#### Scenario: Attribution immutability checked
- **GIVEN** Backend attribution code and tests are inspected
- **WHEN** write-once registration source behavior is evaluated
- **THEN** the auditor MUST record PASS, PARTIAL, FAIL, or NOT VERIFIED with cited paths

### Requirement: Backend ingest and session coverage
Verification SHALL evaluate single/batch ingest, anonymous linking, idempotency, privacy allowlist/denylist, and session timeout behavior.

#### Scenario: Ingest idempotency checked
- **WHEN** duplicate event prevention is evaluated
- **THEN** the auditor MUST record status with evidence from ingest services or tests

### Requirement: Backend installation and server-event coverage
Verification SHALL evaluate installation persistence, multi-device tracking, FCM weak uninstall signals, server-authoritative emits, business-event dedupe, and analytics failure isolation from domain transactions.

#### Scenario: FCM weak signal checked
- **WHEN** invalid FCM handling is evaluated
- **THEN** confirmed-removal-from-FCM-alone MUST cause FAIL if present

### Requirement: Backend aggregates admin and retention coverage
Verification SHALL evaluate DAU/WAU/MAU/retention, Asia/Dhaka periods, aggregation cron idempotency, admin permissions/filters/CSV, timeline privacy, and retention enforcement beyond documentation.

#### Scenario: Retention only documented
- **GIVEN** retention policy exists in documentation
- **AND** no runnable purge/retention enforcement is found
- **WHEN** Backend retention enforcement is evaluated
- **THEN** the status MUST be FAIL or PARTIAL, not PASS

### Requirement: Client platform verification coverage
Verification SHALL evaluate Admin, Flutter, and Customer Web checklists for routes, filters, CSV, attribution, installation durability, sessions, offline queue semantics, shared event names, and UI states.

#### Scenario: Shared event name mismatch
- **GIVEN** Flutter and Customer Web use different names for the same product action
- **WHEN** cross-client catalog parity is checked
- **THEN** the finding MUST be recorded as FAIL or PARTIAL against client/integration coverage

### Requirement: Automated test evidence recording
Where tests can run safely in non-production environments, verification SHALL execute relevant suites and record the command, exit code, and result; where tests cannot run, the report MUST state why.

#### Scenario: Django analytics tests executed
- **WHEN** Backend analytics unit/API tests are runnable
- **THEN** the auditor MUST run them and MUST record command, exit code, and pass/fail outcome in the report

#### Scenario: Device build unavailable
- **GIVEN** Android/iOS build tooling or devices are unavailable
- **WHEN** build verification cannot proceed
- **THEN** the related items MUST be NOT VERIFIED with the tooling blocker stated
