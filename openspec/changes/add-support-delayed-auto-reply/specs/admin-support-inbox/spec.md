# Spec Delta

## ADDED Requirements

### Requirement: Admin can identify automated auto-reply messages

Admin conversation message history (REST and live `message.receive`) MUST expose enough information for clients to distinguish delayed auto-replies from human admin messages. At minimum, auto-replies MUST use `sender_type` `system`. Clients MAY show an automated label; human admin bubbles MUST remain unchanged.

#### Scenario: Auto-reply appears as system in admin history

- **WHEN** a verified admin loads conversation history that includes a dispatched auto-reply
- **THEN** that message is returned with `sender_type` `system` and its stored body text

#### Scenario: Human admin reply remains admin

- **WHEN** a verified admin posts a manual reply
- **THEN** the message is returned with `sender_type` `admin` and is not labeled as an automated auto-reply
