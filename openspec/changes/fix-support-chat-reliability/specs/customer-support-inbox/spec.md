# Spec Delta

## ADDED Requirements

### Requirement: Inbox open marks customer messages read

`GET /api/v1/support/inbox/` (full chat open with message history) MUST mark the customer side as read for that conversation after successful authorization, clearing `customer_unread_count` for badge purposes. A separate unread-summary endpoint (see `support-unread-badge`) MUST exist for badge polling and MUST NOT mark messages read.

#### Scenario: Full inbox GET clears unread

- **WHEN** an authenticated customer requests `GET /api/v1/support/inbox/` while unread admin messages exist
- **THEN** the returned conversation metadata shows `customer_unread_count` as zero and subsequent unread-summary calls return zero until new unread admin messages arrive

#### Scenario: Badge poll does not clear via inbox GET

- **WHEN** the customer app needs only the unread badge value
- **THEN** it MUST use the unread-summary API rather than calling full inbox GET solely to read the count

### Requirement: Customer unread updates when admin messages arrive

When an admin message is persisted to the customer's conversation, `customer_unread_count` MUST increase according to existing send rules until the customer opens the chat or marks read. Live `message.receive` and/or conversation summary events MUST carry enough unread information for connected customers to update a Chat button badge without relying on the generic notifications badge.

#### Scenario: Admin message increments customer unread

- **WHEN** an admin posts a message to the customer's conversation and the customer has not marked it read
- **THEN** `customer_unread_count` is greater than before the post and is visible on unread-summary and conversation metadata responses
