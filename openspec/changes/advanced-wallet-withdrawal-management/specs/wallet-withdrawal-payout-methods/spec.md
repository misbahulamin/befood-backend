# Spec Delta

## Purpose

Defines customer withdrawal payout method selection and method-specific account information validation for bKash, Nagad, and Bank Transfer destinations.

## ADDED Requirements

### Requirement: Customer can discover enabled withdrawal payout methods
The system SHALL expose the currently enabled withdrawal payout methods to authenticated verified customers, including a stable method code, display name, and the account fields required for that method. Disabled methods MUST NOT appear as selectable options on the customer create path.

#### Scenario: Enabled methods listed for customer
- **WHEN** a verified customer requests available withdrawal payout methods and bKash, Nagad, and Bank Transfer are enabled
- **THEN** the response includes those three methods with their required account field descriptors

#### Scenario: Disabled method omitted
- **WHEN** admin disables Nagad and a verified customer requests available methods
- **THEN** Nagad is absent from the customer-selectable method list

### Requirement: bKash and Nagad require confirmed account numbers
For payout method `bkash` or `nagad`, withdraw create MUST require an account number and a matching confirmation value. Mismatched or blank account numbers MUST be rejected without creating a withdraw request.

#### Scenario: Matching bKash numbers accepted
- **WHEN** a customer submits withdraw with method `bkash` and identical account and confirm account numbers that pass format validation
- **THEN** validation for those fields succeeds

#### Scenario: Mismatched Nagad confirm rejected
- **WHEN** a customer submits withdraw with method `nagad` where confirm account number differs from account number
- **THEN** the system rejects the request and creates no withdraw transaction

### Requirement: Bank transfer requires structured account details
For payout method `bank`, withdraw create MUST require bank name, bank account number, account holder name, and branch name. Routing number MUST be required only when configuration marks it required. Incomplete bank details MUST be rejected.

#### Scenario: Complete bank details accepted
- **WHEN** a customer submits withdraw with method `bank` and all required bank fields populated
- **THEN** bank-account validation succeeds for those fields

#### Scenario: Missing account holder rejected
- **WHEN** a customer submits withdraw with method `bank` without account holder name
- **THEN** the system rejects the request and creates no withdraw transaction

### Requirement: Disabled payout method cannot be selected
Withdraw create and charge preview MUST reject a payout method that is disabled or unknown, even if the client hardcodes the method code.

#### Scenario: Disabled method on create
- **WHEN** a customer posts withdraw create with a disabled payout method
- **THEN** the system responds with a validation error and does not reserve wallet funds

### Requirement: Sensitive payout account data is protected
Full payout account details MUST be available to verified admins reviewing the request. Customer-facing responses MUST mask account numbers. Logs and public error payloads MUST NOT dump full bank or mobile-wallet account numbers.

#### Scenario: Customer history masks account number
- **WHEN** a customer retrieves a withdraw transaction they own
- **THEN** the response includes a masked account number and does not expose the full stored account number
