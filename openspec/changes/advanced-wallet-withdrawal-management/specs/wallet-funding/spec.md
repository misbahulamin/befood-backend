# Spec Delta

## MODIFIED Requirements

### Requirement: Customer can withdraw from wallet with manual debit
The system SHALL allow an authenticated verified customer to request a withdraw by posting a positive monetary `amount` not exceeding the backend-computed withdrawable balance, plus an enabled payout method and validated payout account details. Successful create MUST immediately reserve/debit the customer recharge wallet by the **gross** requested amount, create a `pending` ledger transaction with `type=withdraw` and `direction=debit`, persist payout method, account details, withdrawal charge, net payout, and charge-configuration snapshot, and return the updated wallet with the transaction. The ledger `method` MUST record the selected payout method (`bkash`, `nagad`, or `bank`). Insufficient withdrawable funds, disabled methods, invalid account details, non-positive net payout, and frozen wallets MUST reject without creating a reservation. Admin approve later completes the request; admin reject releases the reservation. Commission MUST NOT be withdrawn.

#### Scenario: Successful manual withdraw
- **WHEN** an authenticated verified customer with withdrawable balance at least `400.00` posts a withdraw of `400.00` with enabled method `bank` and valid bank account details whose calculated charge is `10.00`
- **THEN** the system responds with success, recharge/balance decrease by `400.00`, a `pending` `withdraw` transaction exists with method `bank`, charge `10.00`, net payout `390.00`, and no Admin Wallet custody debit yet

#### Scenario: Withdraw exceeds balance
- **WHEN** a customer posts a withdraw amount greater than backend `withdrawable_balance`
- **THEN** the system rejects the operation and the balance remains unchanged

#### Scenario: Frozen wallet cannot withdraw
- **WHEN** a customer whose wallet `status` is `frozen` posts a withdraw
- **THEN** the system rejects the operation and does not debit the balance

#### Scenario: Amount-only withdraw rejected
- **WHEN** a customer posts withdraw with amount but without payout method and account details
- **THEN** the system responds with validation error and creates no withdraw transaction

### Requirement: Funding operations support idempotent retries
The system SHALL accept an optional idempotency key on recharge and withdraw. When the same customer reuses the same key with the same effective funding request, the system MUST return the original successful result without applying the balance change twice. When the same key is reused with a different amount, payout method, account fingerprint, or other effective payload fields, the system MUST respond `409 Conflict`.

#### Scenario: Replay same idempotency key does not double credit
- **WHEN** a customer successfully recharges with an idempotency key and then retries the same recharge with the same key and amount
- **THEN** the system returns the original transaction outcome and the wallet is credited only once

#### Scenario: Idempotency key reused with different amount
- **WHEN** a customer reuses an idempotency key for a funding request with a different amount
- **THEN** the system responds `409 Conflict` and does not apply an additional balance change

#### Scenario: Withdraw idempotency key reused with different payout method
- **WHEN** a customer reuses a withdraw idempotency key with a different payout method than the original request
- **THEN** the system responds `409 Conflict` and does not create a second reservation

### Requirement: Funding model is gateway-ready without live gateway integration
The system SHALL persist `method` and `status` on funding transactions. Customer recharge continues to accept provider methods with offline verification. Customer withdraw MUST accept payout methods `bkash`, `nagad`, and `bank` for destination routing under the manual admin-payout workflow. This release MUST NOT call automated provider payout APIs or claim an external payout succeeded until an admin approves after offline transfer. Reserved method values MUST include at least `manual`, `bkash`, `nagad`, and `bank`.

#### Scenario: Manual path completes without gateway
- **WHEN** a customer creates a withdraw with method `bkash` and valid account details
- **THEN** the transaction `method` is `bkash` and `status` is `pending` without calling an external payout provider

#### Scenario: Schema reserves gateway methods
- **WHEN** wallet funding transactions are stored
- **THEN** the `method` field allows `bkash`, `nagad`, and `bank` as values used by recharge and/or withdraw flows

### Requirement: Successful withdraw syncs Admin Wallet custody
When a pending customer withdraw is successfully **approved**, the system MUST debit the platform Admin Wallet custody ledger for the **net payout amount** (idempotent per customer wallet transaction), while the customer wallet remains reserved at the gross amount already deducted at create. If Admin Wallet custody cannot cover the net debit, the system MUST reject the approve without changing the pending reservation or customer wallet balances. Withdraw create alone MUST NOT debit Admin Wallet custody.

#### Scenario: Withdraw debits customer wallet and Admin Wallet together
- **WHEN** a verified admin approves a pending withdraw with gross `400.00` and net payout `390.00` and Admin Wallet float is sufficient
- **THEN** the customer wallet stays at the already-reserved gross deduction, the withdraw becomes `completed`, and Admin Wallet receives a custody debit of `390.00` for that withdraw transaction

#### Scenario: Admin Wallet float shortfall rejects withdraw
- **WHEN** an admin approves a withdraw whose net payout exceeds Admin Wallet balance
- **THEN** the system rejects the approve, the withdraw remains `pending`, and the customer reservation is unchanged

## ADDED Requirements

### Requirement: Admin withdraw approve captures payout proof fields
When a verified admin approves a pending customer withdraw, the system MUST accept optional external transaction/bank reference and admin note, persist processed-by and processed-at, re-validate that the pending reservation and wallet state are still eligible, and complete the withdraw only after successful custody debit for the net payout.

#### Scenario: Approve stores external reference
- **WHEN** a verified admin approves a pending withdraw with external reference `TRX-123`
- **THEN** the completed withdraw stores that reference with reviewer identity and timestamp

### Requirement: Admin withdraw reject releases reservation with reason
When a verified admin rejects a pending customer withdraw, the system MUST require or accept a rejection reason per existing reject contract, credit the reserved gross amount back to recharge, set status to `failed`, and MUST NOT debit Admin Wallet custody for that request.

#### Scenario: Reject restores reserved gross
- **WHEN** a verified admin rejects a pending withdraw that reserved `400.00`
- **THEN** customer recharge increases by `400.00`, status is `failed`, and no Admin Wallet `customer_withdraw` debit exists for that request

### Requirement: Admin funding withdraw representation includes payout breakdown
Verified-admin withdraw funding list and detail responses MUST include payout method, withdrawal charge, net payout, payment account information, charge snapshot summary, subscription status, and current wallet balance context needed for manual payout review, in addition to existing funding request fields.

#### Scenario: Admin detail shows net payout and account
- **WHEN** a verified admin retrieves a pending withdraw detail
- **THEN** the response includes gross amount, charge, net payout, payout method, and payment account information
