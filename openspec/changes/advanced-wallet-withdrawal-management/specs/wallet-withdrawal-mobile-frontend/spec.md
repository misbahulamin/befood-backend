# Spec Delta

## Purpose

Defines Mobile App contracts for a professional withdrawal screen, backend-driven charge preview, and withdrawal history details using banking-style customer statuses.

## ADDED Requirements

### Requirement: Withdraw screen shows balances and payout controls
The Mobile App withdraw screen MUST show current wallet balance, available withdrawable balance from the backend, amount input, payout method selection, method-specific account fields, withdrawal charge, net receive amount, wallet deduction, and a confirm action.

#### Scenario: Screen loads backend withdrawable
- **WHEN** a verified customer opens the withdraw screen
- **THEN** available withdrawable balance is rendered from the backend wallet/withdrawable field and not from a hardcoded meal-stop subtraction

### Requirement: Charge and net update from backend preview
When the customer changes amount or payout method, the Mobile App MUST refresh charge and net receive amounts from the backend preview API. Local arithmetic MUST NOT be treated as the final charge.

#### Scenario: Method change refreshes preview
- **WHEN** a customer enters `400.00` and switches from bKash to Bank Transfer
- **THEN** the app calls preview for the new method and updates displayed charge and net receive from the response

### Requirement: Confirm uses create API with account details
Confirm withdrawal MUST submit amount, selected payout method, validated account fields, and optional idempotency key to the backend create endpoint. The app MUST block confirm when required fields are incomplete or preview/create validation fails.

#### Scenario: Incomplete bKash confirm blocked
- **WHEN** the customer selects bKash without entering matching account numbers
- **THEN** confirm is blocked client-side and no withdraw create request is sent

### Requirement: History shows professional withdraw details
Customer wallet transaction history and withdraw detail MUST show requested amount, payout method, masked account number, withdrawal charge, net receive amount, date, customer-facing status, and external reference when applicable.

#### Scenario: Successful withdraw detail
- **WHEN** a customer opens a completed withdraw detail
- **THEN** the screen shows gross amount, charge, net receive, masked destination, and a Successful (or equivalent mapped) status

### Requirement: Customer-facing status mapping
Internal admin statuses MAY remain `pending` / `completed` / `failed`. Customer-facing labels MUST map to professional banking terminology such as Pending, Processing, Successful, and Failed without changing stored ledger statuses.

#### Scenario: Completed maps to Successful
- **WHEN** a withdraw ledger status is `completed`
- **THEN** the mobile UI presents a Successful customer-facing label

### Requirement: Frontend docs cover mobile withdrawal contracts
Backend MUST publish mobile frontend docs describing withdraw methods, preview, create, and history field contracts for `befood_mobile`.

#### Scenario: Docs include preview example
- **WHEN** an implementer opens the published mobile withdrawal docs
- **THEN** the docs include preview and create request/response examples with charge and net payout fields
