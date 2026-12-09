# Spec Delta

## Purpose

Keeps support message persistence and HTTP flows correct when the channel layer or clients flake, and defines reconnect/resync plus optional send idempotency for reliable delivery.

## ADDED Requirements

### Requirement: Channel broadcast failures do not roll back persisted messages

When a support message or read-state change is successfully persisted, a subsequent channel-layer or Redis fan-out failure MUST be logged and MUST NOT cause the HTTP or WebSocket send operation to fail as if the message were not saved. Clients MAY recover missed live events via history or resync.

#### Scenario: Message saved when broadcast fails

- **WHEN** a customer or admin successfully posts a support message and the channel layer raises a connection or send error during broadcast
- **THEN** the message row remains stored and the send response still indicates success for the persisted message

#### Scenario: Mark-read HTTP succeeds when broadcast fails

- **WHEN** opening a conversation or marking messages read succeeds in the database and broadcast fails
- **THEN** the HTTP response still succeeds and unread counters remain cleared as persisted

### Requirement: Clients can resync after reconnect

After a WebSocket reconnect to an authorized conversation, the client MUST be able to recover missed messages by reloading conversation history (REST inbox/detail) ordered by `created_at` with a stable tie-breaker. The system MUST NOT require page-only polling as the sole durability mechanism; persistence remains the source of truth.

#### Scenario: History fills gaps after disconnect

- **WHEN** a client disconnects during a peer send and later reconnects and loads conversation history
- **THEN** the previously persisted peer message appears in history even if the live `message.receive` event was missed

### Requirement: Optional client send idempotency key

The system SHALL accept an optional client-provided idempotency key (header or payload field as documented) on REST and WebSocket support sends scoped to the authenticated sender and conversation. Replaying the same key with the same body MUST return the original message without creating a duplicate. Reusing the same key with a different body MUST be rejected with a conflict or validation error.

#### Scenario: Retry with same key does not duplicate

- **WHEN** an authenticated sender posts a message with idempotency key `K` and later retries the same conversation send with key `K` and the same body
- **THEN** only one `SupportMessage` exists for that submission and the client receives the original message identity

#### Scenario: Same key different body rejected

- **WHEN** an authenticated sender reuses idempotency key `K` on the same conversation with a different body
- **THEN** the system MUST NOT create a second message under that key and MUST signal a conflict or validation failure
