# Spec Delta

## ADDED Requirements

### Requirement: Offline customer receives FCM when auto-reply is dispatched

When a delayed support auto-reply `system` message is created and the customer has no active conversation WebSocket presence, the system SHALL reuse the existing inbox + FCM helpers (same support routing keys) as a best-effort alert. Push failure MUST NOT roll back the message or invent a parallel notification stack.

#### Scenario: Offline customer gets push on auto-reply

- **WHEN** an auto-reply system message is saved and the customer is not present on the conversation WebSocket
- **THEN** the system attempts in-app inbox notification and FCM to the customer's device tokens

#### Scenario: Online customer skips redundant auto-reply push

- **WHEN** an auto-reply system message is saved and the customer is actively present on the conversation WebSocket
- **THEN** the system MUST still persist the message and MAY skip FCM while the live `message.receive` event is delivered

#### Scenario: Auto-reply persists if push fails

- **WHEN** FCM is misconfigured or send fails after an auto-reply is saved
- **THEN** the support message remains stored and dispatch still succeeds
