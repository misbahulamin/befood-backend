# Spec Delta

## MODIFIED Requirements

### Requirement: Offline customer receives FCM when admin replies

When a verified admin successfully posts a support reply (REST or WebSocket) and the customer has **no active support WebSocket presence** for that conversation, the system SHALL schedule a best-effort customer alert using existing `create_inbox_notification` and FCM send helpers. The notification **title** MAY remain a stable support brand label. The notification **body** MUST be a preview of the admin message content (truncated safely for length), not a generic “reply received” placeholder. Payload MUST include support routing keys (`type`/`screen`) and conversation public id strings. FCM/inbox failure MUST NOT roll back the support message.

#### Scenario: Offline customer gets push on admin reply

- **WHEN** an admin reply is saved and the customer is not present on the conversation WebSocket
- **THEN** the system attempts in-app inbox notification and FCM to the customer's device tokens

#### Scenario: Push body shows message preview

- **WHEN** an offline customer receives the support push for an admin message with body text
- **THEN** the notification body includes a preview of that message text rather than only a generic reply-received phrase

#### Scenario: Online customer skips redundant push

- **WHEN** an admin reply is saved and the customer is actively present on the conversation WebSocket
- **THEN** the system MUST still persist the message and MAY skip FCM to avoid duplicate alerts while the live event is delivered

#### Scenario: Message persists if push fails

- **WHEN** FCM is misconfigured or send fails after an admin reply is saved
- **THEN** the support message remains stored and the reply still succeeds

## ADDED Requirements

### Requirement: Admin-initiated first message uses the same preview body

When the offline customer notification path runs for an admin-initiated first message (conversation start), the FCM and in-app inbox **body** MUST use the same message-content preview rules as admin replies. Routing keys and non-rollback behavior remain unchanged.

#### Scenario: First admin message push shows content

- **WHEN** an admin starts a conversation with a message and the customer is offline for that conversation
- **THEN** the scheduled customer notification body includes a preview of that first message text
