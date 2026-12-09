# Spec Delta

## Purpose

Defines professional banking-style customer push notifications for successful and failed wallet withdrawals, including bilingual localization and accurate balance messaging.

## ADDED Requirements

### Requirement: Successful withdrawal sends banking-style push
After a pending customer withdraw is successfully approved and committed, the system SHALL schedule a customer FCM push (when tokens exist) with title conveying withdrawal success and a body that includes gross amount debited, net payout, and available balance. Send failures MUST NOT reverse the already-committed approval.

#### Scenario: Approve schedules success push
- **WHEN** a verified admin successfully approves a pending withdraw of gross `400.00` with net payout `390.00`
- **THEN** after commit the system attempts a customer push including those amounts and the updated available balance

#### Scenario: Missing device tokens does not fail approve
- **WHEN** the customer has no registered device tokens at approve time
- **THEN** approval remains successful and push is skipped

### Requirement: Failed withdrawal sends failure push
After a pending customer withdraw is rejected and reservation release is committed, the system SHALL schedule a customer FCM push stating the withdrawal could not be completed and including the requested amount and available balance consistent with post-release wallet state.

#### Scenario: Reject schedules failure push
- **WHEN** a verified admin rejects a pending withdraw of `400.00` and the reservation is released
- **THEN** after commit the system attempts a customer push indicating failure for that amount and the restored available balance

### Requirement: Withdraw notifications support BN and EN localization
Customer-facing withdrawal success and failure notification title/body templates MUST be available in both English and Bangla. The delivered language MUST follow the project’s existing customer locale/notification language selection rules.

#### Scenario: English success template
- **WHEN** a customer whose notification language resolves to English receives a successful withdraw push
- **THEN** the title and body use the English banking-style templates with inserted amounts

#### Scenario: Bangla failure template
- **WHEN** a customer whose notification language resolves to Bangla receives a failed withdraw push
- **THEN** the title and body use the Bangla templates with inserted amounts

### Requirement: Duplicate resolution does not resend withdraw notifications
Customer withdraw success or failure pushes MUST be scheduled only when approve or reject actually transitions the withdraw from `pending` to a terminal status. A subsequent resolve attempt on an already-processed request MUST NOT schedule another customer notification.

#### Scenario: Second approve does not resend
- **WHEN** an admin retries approve on an already completed withdraw
- **THEN** the system returns the existing conflict outcome without scheduling another success push
