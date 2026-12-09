# Spec Delta

## Purpose

Schedules and delivers Messenger-style delayed Support auto-replies only when no admin replies in time, with cooldown, hours-based templates, and race-safe cancel/dispatch.

## ADDED Requirements

### Requirement: Schedule delayed auto-reply after customer message

When Support Auto Reply is enabled and a customer successfully posts a support message (REST or WebSocket), the system SHALL schedule exactly one pending auto-reply for that conversation due after the configured delay, unless a pending job already exists or the 24-hour cooldown blocks scheduling.

#### Scenario: First customer message schedules job

- **WHEN** auto-reply is enabled, no pending job exists for the conversation, cooldown allows it, and the customer posts a message
- **THEN** the system creates a pending auto-reply due at now plus `delay_minutes`

#### Scenario: Disabled setting skips schedule

- **WHEN** auto-reply is disabled and a customer posts a message
- **THEN** the system MUST NOT create a pending auto-reply

### Requirement: Multiple customer messages do not reset or multiply schedules

While a pending auto-reply exists for a conversation, additional customer messages MUST NOT create additional pending jobs and MUST NOT reset the waiting timer.

#### Scenario: Second customer message keeps original due time

- **WHEN** a pending auto-reply already exists and the same customer sends another message before it fires
- **THEN** the system keeps a single pending job with the original due time

### Requirement: Admin reply cancels pending auto-reply

When a verified admin successfully posts a support reply to a conversation that has a pending auto-reply, the system SHALL cancel that pending job so no automatic message is sent for that wait window.

#### Scenario: Admin replies before due time

- **WHEN** an admin reply is saved before the pending auto-reply due time
- **THEN** the pending job is cancelled and no auto-reply message is created for that job

### Requirement: Hours-based template selection at send time

When a due pending auto-reply is dispatched, the system SHALL evaluate the current wall clock in `Asia/Dhaka` against configured opening and closing times and select the during-hours or outside-hours template. Opening/closing spanning midnight MUST treat times after close and before open as outside hours.

#### Scenario: Send during support hours

- **WHEN** dispatch runs and Asia/Dhaka local time is within the configured open interval (inclusive of open, exclusive of close unless documented otherwise)
- **THEN** the during-hours template body is used for the auto-reply message

#### Scenario: Send outside support hours

- **WHEN** dispatch runs and Asia/Dhaka local time is outside the configured open interval
- **THEN** the outside-hours template body is used for the auto-reply message

### Requirement: Pre-send guards prevent stale or duplicate delivery

Immediately before creating the auto-reply message, the system MUST re-check that auto-reply is still enabled, the pending job is still pending, no admin message was posted after the triggering wait started (or the job was not cancelled), and the customer has not already received an auto-reply within the last 24 hours. Failures of these checks MUST skip send without creating a duplicate message. Concurrent workers MUST NOT deliver two auto-replies for the same pending job.

#### Scenario: Disabled at dispatch skips send

- **WHEN** a due job is processed but auto-reply has been disabled since schedule time
- **THEN** the system marks the job skipped/cancelled and does not create a message

#### Scenario: Twenty-four hour cooldown

- **WHEN** the customer already received an auto-reply within the previous 24 hours
- **THEN** the system MUST NOT send another auto-reply and MUST NOT leave an active pending job that would send one

#### Scenario: Race-safe claim

- **WHEN** two workers attempt to process the same due pending job
- **THEN** at most one auto-reply `SupportMessage` is created

### Requirement: Auto-reply posts as system message with durable body

A successful dispatch MUST create a permanent `SupportMessage` with `sender_type` `system`, body equal to the selected template text at send time, and metadata linking the template version used. The body stored on the message MUST remain stable if templates later change. Auto-replies MUST NOT recursively schedule new auto-replies.

#### Scenario: Message appears in history after dispatch

- **WHEN** a pending job is successfully dispatched
- **THEN** inbox history for that conversation includes a `system` message with the selected template text

#### Scenario: System message does not schedule another auto-reply

- **WHEN** an auto-reply system message is created
- **THEN** the system MUST NOT schedule a new pending auto-reply because of that message

### Requirement: Background processing without client apps

The system SHALL process due pending auto-replies via a server-side background job (management command invoked by managed cron or equivalent existing scheduler) so delivery continues when mobile and admin clients are closed.

#### Scenario: Cron processes due jobs

- **WHEN** the auto-reply processor runs and one or more pending jobs are due
- **THEN** eligible jobs are dispatched or skipped according to the pre-send guards without requiring an open client session
