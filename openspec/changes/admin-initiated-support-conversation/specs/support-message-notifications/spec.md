## ADDED Requirements

### Requirement: Offline customer notified for an admin-initiated first message

The offline-notification rule for admin messages MUST apply to an admin-initiated conversation, not only to replies in a pre-existing thread. When a verified admin starts a conversation with a message and the customer has no active WebSocket presence for that conversation, the system SHALL schedule the existing best-effort customer FCM and in-app inbox notification with the support routing keys (`type`/`screen`) and the conversation `public_id`. The notification payload MUST reference the created admin message. When the customer is online for that conversation the system MAY skip the push while still persisting the message. FCM or inbox failure MUST NOT roll back the conversation or the message.

#### Scenario: Offline customer gets push for the first admin message

- **WHEN** an admin starts a conversation with a message and the customer is not present on that conversation's WebSocket
- **THEN** the system attempts the existing in-app inbox notification and FCM to the customer's device tokens

#### Scenario: Online customer skips redundant push

- **WHEN** an admin starts a conversation with a message while the customer is actively present on that conversation's WebSocket
- **THEN** the message is still persisted and the live event is delivered, and FCM MAY be skipped

#### Scenario: Notification failure keeps the conversation

- **WHEN** FCM or inbox notification fails after an admin-initiated message is saved
- **THEN** the conversation and message remain stored and the start request still succeeds
