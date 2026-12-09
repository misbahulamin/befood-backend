# Spec Delta

## ADDED Requirements

### Requirement: Customer receives auto-replies as normal chat messages

Dispatched delayed auto-replies MUST appear in the customer's support inbox history and live `message.receive` stream as permanent messages with `sender_type` `system`, readable body text, timestamps, and unread/read semantics consistent with messages from BeFood support (customer unread increments when unread; marking the inbox read clears them). Customers MUST NOT be able to delete these messages.

#### Scenario: Customer history includes auto-reply

- **WHEN** an authenticated customer requests `GET /api/v1/support/inbox/` after an auto-reply was dispatched
- **THEN** the paginated message list includes the `system` auto-reply body in chronological order

#### Scenario: Auto-reply increments customer unread until read

- **WHEN** an auto-reply is created while the customer has not marked the conversation read
- **THEN** `customer_unread_count` increases accordingly and decreases when the customer marks messages read per existing read rules
