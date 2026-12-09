# Spec Delta

## ADDED Requirements

### Requirement: Heartbeat keeps presence fresh while connected

While a support WebSocket connection remains open, clients MUST send a documented presence heartbeat (for example `presence.ping`) at an interval shorter than the server presence TTL. The system SHALL refresh presence TTL on heartbeat so an active connection is not shown as offline solely due to TTL expiry.

#### Scenario: Ping refreshes online state

- **WHEN** an authenticated customer remains connected and sends `presence.ping` before the presence TTL expires
- **THEN** presence lookups for that conversation continue to treat the customer as online

### Requirement: Admin inbox connection contributes admin online presence

When a verified admin connects to the admin inbox WebSocket, the system SHALL mark that admin as an online support agent for presence purposes (global agent presence). Disconnect, auth expiry, or session end MUST clear that agent presence when no other admin support connections remain for that user. Conversation-scoped presence MAY additionally be set when the admin joins a conversation socket.

#### Scenario: Admin on inbox shows as online to customers

- **WHEN** a verified admin is connected to the admin inbox WebSocket and a customer views support agent online status
- **THEN** the customer-facing agent-online signal MUST reflect that an admin agent is online

#### Scenario: Admin disconnect clears agent presence

- **WHEN** that admin's last support WebSocket disconnects and no other admin support presence remains for them
- **THEN** subsequent agent-online lookups MUST treat that admin as offline

### Requirement: Offline notification presence uses conversation-scoped customer presence

Skipping customer FCM because the customer is “online” MUST use conversation-scoped presence for that conversation's WebSocket (customer actively present on that thread), not a stale or global flag that outlives the connection. If presence TTL expires without heartbeat, the system MUST treat the customer as not present for skip-push decisions.

#### Scenario: Expired presence allows push

- **WHEN** an admin posts a reply after the customer's conversation presence key has expired and no heartbeat refreshed it
- **THEN** the system MUST NOT skip offline customer notification solely based on that expired presence

### Requirement: Reconnect restores online presence

After a client reconnects successfully to an authorized support WebSocket, the system SHALL mark the participant online again and MAY broadcast `presence.online` to peers so UIs update without a full page reload.

#### Scenario: Customer reconnect shows online again

- **WHEN** a customer reconnects to their conversation WebSocket after a transient disconnect
- **THEN** authorized admin subscribers MAY receive `presence.online` for that customer and presence lookups treat them as online while connected with valid TTL
