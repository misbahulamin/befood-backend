# Spec Delta

## MODIFIED Requirements

### Requirement: Customer can list and retrieve owned wallet transactions
The system SHALL provide paginated transaction history for the caller’s wallet, ordered newest first. Each transaction MUST expose `public_id`, `type`, `direction`, `amount`, `balance_after`, `status`, `method`, `note` (nullable/empty allowed), and timestamps. When the transaction is a meal-delivery payment, the response MUST also expose the structured meal-payment context defined by this capability. When the transaction is a customer withdraw, the response MUST also expose the structured withdraw payout summary defined by this capability. Transaction detail lookup MUST use `public_id` and MUST enforce ownership. The system MUST NOT expose another customer’s transactions.

#### Scenario: List transactions
- **WHEN** an authenticated verified customer with prior completed transactions requests the transaction list
- **THEN** the system responds `200` with a paginated list of that customer’s transactions ordered newest first

#### Scenario: Transaction detail by public_id
- **WHEN** an authenticated verified customer requests a transaction by its `public_id` that belongs to their wallet
- **THEN** the system responds `200` with that transaction’s public fields

#### Scenario: Foreign transaction is not found
- **WHEN** an authenticated verified customer requests a transaction `public_id` belonging to another customer
- **THEN** the system responds `404 Not Found`

#### Scenario: Meal payment detail includes service context
- **WHEN** an authenticated verified customer retrieves a meal-delivery payment transaction by `public_id`
- **THEN** the response includes meal period, service date, and meal/package name for that payment

#### Scenario: Withdraw detail includes payout summary
- **WHEN** an authenticated verified customer retrieves a withdraw transaction by `public_id`
- **THEN** the response includes payout method, masked account number, withdrawal charge, net receive amount, and customer-safe status fields without full sensitive account numbers

## ADDED Requirements

### Requirement: Wallet transactions expose withdraw payout summary
For wallet transactions with `type=withdraw`, customer list and detail responses MUST expose structured withdraw fields so clients can render banking-style history without undocumented parsing. Exposed fields MUST include at least: payout method, masked payment account number, withdrawal charge, net receive/payout amount, and external transaction reference when present. Non-withdraw transactions MUST omit these fields or return them as null/absent without breaking existing clients.

#### Scenario: List includes withdraw payout fields after create
- **WHEN** a verified customer lists wallet transactions after creating a pending withdraw
- **THEN** that withdraw item includes payout method, masked account number, charge, and net receive amount

#### Scenario: Recharge transaction has no withdraw payout block
- **WHEN** a verified customer lists wallet transactions that include a `recharge` credit
- **THEN** the recharge item does not present withdraw charge/net-receive as required withdraw fields (null/absent)

### Requirement: Customer-facing withdraw status mapping is available
Customer withdraw responses MUST expose a customer-facing status label or code mapped from internal ledger status using banking terminology (Pending, Processing, Successful, Failed) while preserving the internal `status` value used by admin workflows.

#### Scenario: Completed maps to Successful for customers
- **WHEN** a withdraw transaction has internal status `completed`
- **THEN** the customer response includes a Successful customer-facing status mapping
