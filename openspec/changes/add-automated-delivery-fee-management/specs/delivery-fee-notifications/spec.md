# Spec Delta

## Purpose

Sends customer inbox and push notifications for monthly delivery-fee billing outcomes through the existing notification infrastructure with English default and Bengali localization support.

## ADDED Requirements

### Requirement: Successful monthly deduction notifies the customer
After a successful monthly delivery-fee wallet debit, the system SHALL send a customer notification (inbox and best-effort push) stating that the monthly delivery fee amount for the billing month was deducted from the BeFood wallet.

#### Scenario: Default English success copy
- **WHEN** a monthly fee of 350.00 BDT for December 2026 is paid
- **THEN** the customer receives a notification with English default title/body that includes the amount and billing month

### Requirement: Notifications are best-effort and post-commit
Notification failures MUST NOT roll back a completed wallet debit or paid billing record, and notifications MUST be triggered only after the debit/status change has committed.

#### Scenario: Push failure keeps payment
- **WHEN** FCM delivery fails after a successful monthly debit
- **THEN** the billing remains paid and the wallet debit remains completed

### Requirement: Retry does not spam duplicate success notifications
The system MUST send at most one success notification per paid monthly billing record.

#### Scenario: Second retry after paid
- **WHEN** a retry path observes an already paid billing
- **THEN** no additional success notification is sent

### Requirement: Localization supports English and Bengali
Notification templates MUST support English and Bengali with English as the default language when the customer language is unset.

#### Scenario: Bengali preferred
- **WHEN** the customer’s preferred language is Bengali
- **THEN** the monthly deduction notification body is delivered in Bengali
