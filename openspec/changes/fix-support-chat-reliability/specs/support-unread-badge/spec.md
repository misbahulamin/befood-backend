# Spec Delta

## Purpose

Provides a reliable customer chat-button unread count driven by support conversation counters, separate from the generic notifications inbox badge, with clear-on-seen when the customer opens the chat.

## ADDED Requirements

### Requirement: Chat unread count is independent of notification inbox badge

The customer app MUST display unread support message count on the Chat button using the support conversation's `customer_unread_count` (or an API that exposes that same counter). The system MUST NOT require clients to reuse the generic notifications icon badge count as the Chat button badge.

#### Scenario: Chat badge uses support unread

- **WHEN** a customer has unread admin support messages and also has unrelated unread inbox notifications
- **THEN** the Chat button badge reflects only the support `customer_unread_count`, not the generic notification unread total

### Requirement: Customer can fetch unread without marking messages read

The system SHALL provide an authenticated customer endpoint that returns the caller's support conversation `public_id` and current `customer_unread_count` without marking messages as read and without clearing `customer_unread_count`. Unauthenticated callers MUST receive `401`. Users without a customer profile MUST receive `403`.

#### Scenario: Unread summary leaves counters intact

- **WHEN** an authenticated customer requests the unread summary while `customer_unread_count` is greater than zero
- **THEN** the response includes that count and after the request the conversation's unread count and unread message flags remain unchanged

#### Scenario: Unauthenticated unread summary denied

- **WHEN** an unauthenticated client requests the unread summary
- **THEN** the system responds `401 Unauthorized`

### Requirement: Opening the chat clears customer unread

When the customer opens the support chat in a way that loads message history for reading (existing inbox open or an explicit mark-read action), the system SHALL clear `customer_unread_count` and mark non-customer messages read for that customer side, and SHALL broadcast the updated unread state to authorized realtime subscribers when the channel layer is available.

#### Scenario: Chat open zeros the badge source

- **WHEN** a customer opens their support chat history after receiving unread admin messages
- **THEN** `customer_unread_count` becomes zero and subsequent unread-summary responses return zero until a new unread admin message arrives

#### Scenario: Live unread update after mark read

- **WHEN** the customer marks the conversation read while peers are connected
- **THEN** authorized subscribers MAY receive a `message.read` (or equivalent) event that includes the updated `customer_unread_count`
