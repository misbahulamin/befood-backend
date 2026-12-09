# Spec Delta

## Purpose

Defines Admin Frontend contracts for withdrawal charge configuration on Settings and for managing customer withdraw requests with payout destination and net payout visibility.

## ADDED Requirements

### Requirement: Settings exposes Withdrawal Configuration section
The Admin Frontend Settings page (`/admin/settings` or equivalent) SHALL include a Withdrawal Configuration section that loads and saves per-method withdrawal settings through the backend admin withdrawal-config API. The UI MUST show enable/disable, fixed charge, percentage charge, base adjustment, and optional min/max for each method.

#### Scenario: Admin updates bank fixed charge in settings
- **WHEN** a verified admin sets Bank Transfer fixed charge to `10.00` and saves
- **THEN** the UI persists via the admin config API and shows the saved value on reload

### Requirement: Withdraw management shows payout and fee breakdown
The Admin Frontend withdraw funding list/detail MUST display customer identity, subscription status, current wallet balance, requested gross amount, payout method, withdrawal charge, net payout amount, payment account information, timestamps, status, processed-by, and external transaction reference when present.

#### Scenario: Admin sees amount to transfer
- **WHEN** an admin opens a pending withdraw of gross `400.00` with charge `10.00`
- **THEN** the UI shows net payout / amount to transfer `390.00` and total wallet deduction `400.00`

### Requirement: Approve captures external reference and note
The Admin Frontend approve flow for withdraw MUST show payout account details and net payout, allow optional external transaction/bank reference and admin note, and require explicit confirmation before calling the approve API.

#### Scenario: Approve with bank reference
- **WHEN** an admin confirms approve with external reference `BANK-998877`
- **THEN** the client submits that reference with the approve request and shows the completed result

### Requirement: Reject requires reason capture
The Admin Frontend reject flow for withdraw MUST allow entering a rejection reason and MUST call the existing reject API with that reason.

#### Scenario: Reject with reason
- **WHEN** an admin rejects a pending withdraw with reason `Invalid account number`
- **THEN** the client submits that reason and the UI reflects the failed status after success

### Requirement: Frontend docs cover admin withdrawal contracts
Backend MUST publish frontend integration docs describing the withdrawal config API, funding withdraw representation fields, and approve/reject payloads so `befood-frontend` can implement without guessing.

#### Scenario: Docs list required admin fields
- **WHEN** an implementer opens the published admin withdrawal frontend docs
- **THEN** the docs include request/response examples for config save and withdraw approve/reject including net payout and account fields
