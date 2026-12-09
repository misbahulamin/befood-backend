# Spec Delta

## Purpose

Defines admin-configurable withdrawal charges, safe fixed/percentage/combined calculation, customer preview, and immutable per-request charge snapshots.

## ADDED Requirements

### Requirement: Admin can configure per-method withdrawal charges
Verified admins MUST be able to configure each withdrawal payout method with display name, enable/disable, fixed charge, percentage charge, percentage base adjustment, and optional minimum and maximum withdrawal amounts. Configuration MUST use structured numeric fields only. The system MUST NOT evaluate arbitrary admin-supplied code or formula text.

#### Scenario: Admin updates bKash percentage settings
- **WHEN** a verified admin sets bKash percentage charge `2.00` and base adjustment `5.00`
- **THEN** subsequent charge previews for bKash use those stored values

#### Scenario: Arbitrary formula text rejected
- **WHEN** a client attempts to store an executable formula string as the charge rule
- **THEN** the system rejects the update and leaves prior configuration unchanged

### Requirement: Central service calculates charge and net payout
Given a gross requested amount and enabled payout method, the system MUST compute withdrawal charge and net payout using Decimal arithmetic quantized to two decimal places. Supported modes are fixed only, percentage only (with base adjustment), and fixed plus percentage. Wallet deduction MUST equal the gross requested amount.

#### Scenario: Percentage with base adjustment
- **WHEN** requested amount is `400.00`, base adjustment is `5.00`, and percentage charge is `2%` with no fixed fee
- **THEN** withdrawal charge is `7.90`, net payout is `392.10`, and wallet deduction is `400.00`

#### Scenario: Fixed bank charge
- **WHEN** requested amount is `400.00` and bank fixed charge is `10.00` with zero percentage
- **THEN** withdrawal charge is `10.00`, net payout is `390.00`, and wallet deduction is `400.00`

### Requirement: Charge cannot consume the full payout
The system MUST reject preview and create when withdrawal charge is greater than or equal to the requested amount, or when net payout is not strictly greater than zero.

#### Scenario: Charge equals requested amount rejected
- **WHEN** a customer requests `10.00` and the configured charge evaluates to `10.00` or more
- **THEN** preview and create fail validation without reserving wallet funds

### Requirement: Method min and max bounds are enforced
When a method defines a minimum or maximum withdrawal amount, requested amounts outside that inclusive range MUST be rejected by preview and create.

#### Scenario: Below configured minimum
- **WHEN** a method minimum is `100.00` and the customer requests `50.00`
- **THEN** the system rejects the amount for that method

### Requirement: Customer can preview withdrawal charges
Authenticated verified customers MUST be able to preview charge and net payout for a requested amount and payout method using the same calculation rules as create. Clients MUST treat preview results as informational until create succeeds, and MUST NOT treat local math as authoritative.

#### Scenario: Preview matches create math
- **WHEN** a customer previews `400.00` for an enabled bank method with fixed charge `10.00` and then creates with the same inputs
- **THEN** create stores charge `10.00` and net payout `390.00` matching the preview

### Requirement: Created requests snapshot charge configuration
When a withdraw request is created, the system MUST persist the gross amount, calculated charge, net payout, and an immutable snapshot of the charge configuration and calculation rule used. Later admin configuration changes MUST NOT alter amounts on existing requests.

#### Scenario: Later config change leaves old request intact
- **WHEN** a pending withdraw was created with charge `10.00` and admin later changes that method’s fixed charge to `20.00`
- **THEN** the existing request still shows charge `10.00` and the original configuration snapshot
