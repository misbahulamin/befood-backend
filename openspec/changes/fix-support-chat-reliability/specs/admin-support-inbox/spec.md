# Spec Delta

## ADDED Requirements

### Requirement: Admin inbox page keeps a live inbox WebSocket

The admin Support Inbox UI MUST maintain an authenticated connection to the admin inbox WebSocket while the inbox page is open so conversation list rows update on `conversation.updated` without requiring a full page refresh. When the page is closed or the session expires, the client MUST disconnect cleanly.

#### Scenario: List updates without refresh

- **WHEN** a verified admin has the Support Inbox page open with the inbox WebSocket connected and a customer sends a new message
- **THEN** the conversation list updates last-message preview and admin unread without a manual browser refresh

### Requirement: Admin composer follows Enter-to-send contract

The admin Support Inbox chat composer MUST implement the `support-admin-composer` Enter / Shift+Enter / empty / in-flight rules when sending via WebSocket or REST reply.

#### Scenario: Enter sends from admin panel

- **WHEN** a verified admin focuses the chat composer with a non-empty draft and presses Enter without Shift
- **THEN** the message is submitted through the documented send path
