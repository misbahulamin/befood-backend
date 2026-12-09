# Spec Delta

## Purpose

Defines the admin Support Inbox chat composer contract so Enter sends messages reliably while Shift+Enter inserts newlines and duplicate empty submits are blocked.

## ADDED Requirements

### Requirement: Enter sends and Shift+Enter inserts a newline

The admin Support Inbox message composer SHALL send the current draft when the user presses Enter without Shift, and SHALL insert a newline when the user presses Shift+Enter. Clicking the Send control MUST also send the same draft using the same send path as Enter.

#### Scenario: Enter triggers send

- **WHEN** a verified admin has a non-empty draft in the composer and presses Enter without Shift
- **THEN** the client initiates a send of that draft (WebSocket `message.send` preferred, REST reply fallback when disconnected)

#### Scenario: Shift+Enter does not send

- **WHEN** a verified admin presses Shift+Enter in the composer
- **THEN** a newline is inserted into the draft and no send is initiated for that keypress

#### Scenario: Send button still works

- **WHEN** a verified admin clicks the Send control with a non-empty draft
- **THEN** the client initiates a send of that draft

### Requirement: Empty drafts are not sent

The admin composer MUST NOT submit whitespace-only drafts. The backend MUST continue to reject empty message bodies. The UI MUST keep the draft editable after an empty attempt.

#### Scenario: Empty Enter blocked

- **WHEN** the composer draft is empty or whitespace-only and the admin presses Enter or clicks Send
- **THEN** no message is created and the user remains on the composer without a successful send

### Requirement: In-flight send prevents duplicate submission

While a send request for the current draft is in progress, the admin composer MUST disable or ignore additional Enter/Send submissions for that same draft so a double press does not create duplicate messages. After success or failure, sending MUST be allowed again for a new or retained draft per client rules.

#### Scenario: Double Enter while sending

- **WHEN** an admin presses Enter and immediately presses Enter again before the first send completes
- **THEN** at most one message is persisted for that draft submission
