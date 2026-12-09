# Spec Delta

## MODIFIED Requirements

### Requirement: Successful customer withdraw debits Admin Wallet custody
When a customer wallet withdraw is successfully **approved**, the system SHALL debit the Admin Wallet by the withdraw’s **net payout amount** as a completed `customer_withdraw` transaction (direction `debit`), linked to the customer wallet transaction. If the Admin Wallet balance is insufficient for that net debit, the system MUST reject the approve without changing the customer wallet reservation. Pending withdraw create MUST NOT debit Admin Wallet custody. Customer wallet gross reservation remains the create-time debit and MUST NOT be debited again on approve.

#### Scenario: Customer withdraw decreases Admin Wallet balance
- **WHEN** a verified admin successfully approves a customer withdraw with gross `400.00` and net payout `390.00` and the Admin Wallet balance is at least `390.00`
- **THEN** the Admin Wallet balance decreases by `390.00` and exactly one completed `customer_withdraw` debit of `390.00` exists for that customer wallet transaction

#### Scenario: Insufficient Admin Wallet float blocks customer withdraw
- **WHEN** an admin attempts to approve a withdraw whose net payout is `390.00` but the Admin Wallet balance is less than `390.00`
- **THEN** the system rejects the approve, the customer wallet reservation is unchanged, and no Admin Wallet debit is created

### Requirement: Customer withdraw is custody release not business expense
When a customer wallet withdraw is approved and the Admin Wallet is debited for the net payout, the system MUST post exactly one completed Admin Wallet transaction of type `customer_withdraw` (direction `debit`) for that customer wallet transaction. The debit MUST reduce Admin Wallet available balance and MUST increment `total_customer_withdrawals` by the net payout. The system MUST NOT create an expense-typed Admin Wallet transaction solely because of that withdraw and MUST NOT increment `total_expenses` solely because of that withdraw. Withdrawal charge MUST NOT be posted as an expense or as automatic profit without a separate verified accounting treatment.

#### Scenario: Withdraw approve posts customer_withdraw not expense
- **WHEN** an admin approves a pending customer withdraw with net payout `390.00` and Admin Wallet float covers that amount
- **THEN** the Admin Wallet balance decreases by `390.00`, exactly one completed `customer_withdraw` debit of `390.00` exists for that customer wallet transaction, and lifetime `total_expenses` is unchanged by that debit

#### Scenario: Withdraw approve does not use expense ledger types
- **WHEN** an admin approves a customer withdraw
- **THEN** no Admin Wallet row of type in `EXPENSE_TYPES` is created for that approval event solely due to the customer withdraw custody release

## ADDED Requirements

### Requirement: Withdrawal charge is tracked separately from net payout
Financial records for an approved customer withdraw MUST retain the gross customer wallet deduction, the withdrawal charge, and the net payout as distinct amounts. Reporting consumers MUST be able to distinguish custody outflow (net payout) from withdrawal charge without treating the full charge as verified profit by default.

#### Scenario: Approved withdraw retains gross charge and net
- **WHEN** an admin approves a withdraw with gross `400.00`, charge `10.00`, and net `390.00`
- **THEN** stored financial fields preserve all three amounts and Admin Wallet custody debit equals `390.00`

### Requirement: Provider transfer cost is not inferred from customer charge
If an operator later records an actual external provider transfer cost, that cost MUST be tracked separately from the customer-facing withdrawal charge. Approving a withdraw MUST NOT automatically invent a provider expense equal to the customer charge.

#### Scenario: Approve does not auto-post provider fee expense
- **WHEN** an admin approves a withdraw with customer charge `10.00`
- **THEN** the system does not automatically create a separate provider-fee expense of `10.00` unless an explicit verified expense posting flow is used
