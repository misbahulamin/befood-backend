## ADDED Requirements

### Requirement: Admin can start a conversation with a customer

The system SHALL provide a verified-admin endpoint `POST /api/v1/web/support/conversations/start/` that starts (or resumes) the single support conversation for a customer selected by `customer_public_id`. The request body MUST include a `customer_public_id` and MAY include a non-empty `message` body. The endpoint MUST resolve the customer by `CustomerProfile.public_id`; an unknown `customer_public_id` MUST return `404` and MUST NOT create a conversation. When the customer has no conversation the system MUST create one; when a conversation already exists the system MUST reuse it so that at most one conversation exists per customer (duplicate-prevention MUST hold even under concurrent start calls, relying on the `SupportConversation.customer` one-to-one constraint). Unauthenticated callers MUST receive `401`; authenticated non-admin callers MUST receive `403`.

The response MUST include the conversation detail (same fields as the admin conversation detail), the created `admin` message when `message` was supplied (otherwise `null`), and an indicator of whether a new conversation was created. The endpoint MUST respond `201 Created` when a new conversation is created and `200 OK` when an existing conversation is reused.

#### Scenario: Admin starts an empty conversation

- **WHEN** a verified admin posts `{"customer_public_id": "<uuid>"}` for a registered customer who has no conversation, with no message body
- **THEN** the system creates exactly one conversation and responds `201` with the conversation `public_id` and no message

#### Scenario: Admin sends the first message while starting

- **WHEN** a verified admin posts a valid `customer_public_id` together with a non-empty `message` for a customer who has no conversation
- **THEN** the system creates the conversation, stores one `admin` message with `created_at`, `is_read_by_customer=false`, and `is_read_by_admin=true`, sets last-message metadata and sender to the admin message, increments the customer unread count, and responds `201`

#### Scenario: Starting reuses the existing conversation

- **WHEN** a verified admin starts a conversation for a customer who already has a conversation
- **THEN** the system responds `200` with the same conversation `public_id` and does not create a second conversation

#### Scenario: Duplicate start is prevented

- **WHEN** two start requests for the same customer are processed concurrently
- **THEN** the system ends with exactly one conversation for that customer and both responses reference the same conversation `public_id`

#### Scenario: Unknown customer rejected

- **WHEN** a verified admin posts a `customer_public_id` that matches no customer profile
- **THEN** the system responds `404` and creates no conversation or message

#### Scenario: Non-admin denied

- **WHEN** an authenticated customer calls the start endpoint
- **THEN** the system responds `403 Forbidden`

#### Scenario: Empty message rejected

- **WHEN** a verified admin posts a start request whose `message` is empty or whitespace-only
- **THEN** the system rejects the request with a validation error and does not create a message row

### Requirement: Admin-initiated message uses the shared message pipeline

When the start endpoint includes a message, the system SHALL persist it through the same support message service used by admin replies, so unread counters, last-message metadata, WebSocket broadcast, and offline customer notification behave identically to an admin reply. The admin message MUST be broadcast to the conversation WebSocket group and to the admin inbox group as `conversation.updated`, and an offline customer MUST receive the existing FCM/inbox alert. Failure of broadcast or notification MUST NOT roll back the stored conversation or message.

#### Scenario: Customer receives the first admin message live

- **WHEN** an admin starts a conversation with a message while the customer is connected to that conversation's WebSocket
- **THEN** the customer receives a `message.receive` event containing the admin message and the conversation appears in the customer's inbox

#### Scenario: Admin inbox reflects the new conversation

- **WHEN** an admin starts a conversation with a message
- **THEN** connected admins receive a `conversation.updated` event with the conversation summary and `last_message_sender` of `admin`

#### Scenario: Push failure does not lose the message

- **WHEN** FCM is misconfigured or fails after an admin-initiated message is saved
- **THEN** the conversation and message remain stored and the start request still succeeds

### Requirement: Starting or messaging reopens a closed conversation

When an admin starts a conversation, or posts an admin message to a conversation that is `closed` or `archived`, the system SHALL set that conversation's status to `open` as part of the operation so two-way initiation does not leave a thread in a terminal state.

#### Scenario: Reopen on start

- **WHEN** a verified admin starts a conversation whose current status is `closed`
- **THEN** the returned conversation status is `open`

#### Scenario: Reopen on admin message

- **WHEN** a verified admin sends a message to a `closed` conversation
- **THEN** the conversation status becomes `open` and the message is stored
