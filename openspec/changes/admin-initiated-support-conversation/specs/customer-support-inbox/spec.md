## ADDED Requirements

### Requirement: Admin-initiated conversations appear in the customer inbox

The customer support inbox MUST surface the single conversation for the customer regardless of who initiated it. When an admin starts a conversation and/or sends the first message before the customer has sent any message, `GET /api/v1/support/inbox/` MUST return that same conversation `public_id` and its messages in chronological order, with the admin message distinguishable by `sender_type=admin` and the customer unread count reflecting unseen admin messages until the customer reads them. The system MUST NOT create a second conversation when the customer later opens the inbox or sends a message.

#### Scenario: Admin message visible before any customer message

- **WHEN** an admin has started a conversation and sent a message, and the customer then requests `GET /api/v1/support/inbox/`
- **THEN** the response includes the admin message in chronological order and the conversation `customer_unread_count` reflects unseen admin messages

#### Scenario: Customer opens inbox first after admin start

- **WHEN** an admin started an empty conversation (no messages) and the customer requests `GET /api/v1/support/inbox/`
- **THEN** the response returns the existing conversation (no duplicate) with an empty message list

#### Scenario: Customer reply continues the same thread

- **WHEN** the customer replies (REST or WebSocket) after an admin-initiated conversation
- **THEN** the reply is appended to the same conversation `public_id` and admin unread count increments for the admin side

#### Scenario: Read state and timestamps are preserved

- **WHEN** a conversation contains both admin-initiated and customer messages
- **THEN** each message retains its `created_at` and read flags, and opening the inbox marks the customer side read per existing rules

### Requirement: Customer reply reopens a closed conversation

When an authenticated customer posts a support message to a conversation whose status is `closed` or `archived`, the system SHALL set that conversation's status to `open` so a customer can always continue an existing thread.

#### Scenario: Reply reopens closed thread

- **WHEN** a customer posts a message to a conversation whose status is `closed`
- **THEN** the message is stored in that conversation and the conversation status becomes `open`
