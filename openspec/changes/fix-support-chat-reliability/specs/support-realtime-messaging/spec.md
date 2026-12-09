# Spec Delta

## ADDED Requirements

### Requirement: Admin inbox WebSocket receives conversation updates

Verified admins connected to the admin support inbox WebSocket (`/ws/support/inbox/` or the documented equivalent) MUST receive `conversation.updated` (and related inbox fan-out events) when any customer's support conversation last-message or unread counters change, without requiring that admin to have the conversation thread socket open. Unauthenticated or non-admin connections MUST be rejected.

#### Scenario: Admin on inbox list sees new customer message live

- **WHEN** a customer posts a support message and a verified admin is connected only to the admin inbox WebSocket
- **THEN** that admin receives a live inbox update for the conversation including last-message preview and admin unread state

#### Scenario: Non-admin denied inbox socket

- **WHEN** an authenticated customer attempts to connect to the admin inbox WebSocket
- **THEN** the system MUST reject the connection

### Requirement: Sender receives send acknowledgment with message identity

After a successful `message.send` over WebSocket, the system SHALL deliver an acknowledgment to the sending connection that includes the persisted message `public_id` (and MAY include the full message payload), so the sender UI can replace optimistic drafts without relying only on group broadcast echo.

#### Scenario: WS send ack includes public id

- **WHEN** a connected authorized client successfully sends `message.send` with a non-empty body
- **THEN** that sender receives an acknowledgment event containing the saved message `public_id`

### Requirement: REST and WebSocket share one persistence path

Support messages created via REST reply/send and via WebSocket `message.send` MUST share the same persistence and unread/last-message rules so delivery behavior does not diverge between paths. Both paths MUST attempt the same realtime fan-out when the channel layer is available.

#### Scenario: REST customer send updates admin inbox live

- **WHEN** a customer posts via REST while an admin is on the inbox WebSocket
- **THEN** the admin still receives the inbox conversation update for that message
