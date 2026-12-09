# Spec Delta

## Purpose

Gives verified admins customer-scoped CRM notes with list, append, and in-place edit, including distinct not-found errors so operators can tell customer vs note failures apart.

## ADDED Requirements

### Requirement: Nested note update is customer-scoped
The system SHALL expose `PATCH /api/v1/web/customers/{customer_public_id}/notes/{note_public_id}/` for verified admins and SHALL update only a note that belongs to that customer, without creating a new note row or changing creation order.

#### Scenario: Successful update of an existing note
- **WHEN** a verified admin PATCHes a valid non-empty body for a note public id that belongs to the given customer
- **THEN** the API returns `200` with the updated note, the same note public id remains, `created_by` and `created_at` are unchanged, and `updated_by` / `updated_at` reflect the acting admin when the body changed

#### Scenario: History note stays in creation order after edit
- **WHEN** a verified admin updates an older note that is not the newest by created time
- **THEN** the note is updated in place and does not become the latest note solely because it was edited

#### Scenario: Other admin’s note can be edited
- **WHEN** a verified admin updates a note created by a different verified admin
- **THEN** the API accepts the update and records the acting admin as last updater while keeping the original creator

#### Scenario: Cross-customer note id is rejected
- **WHEN** a verified admin PATCHes a note public id that exists under a different customer
- **THEN** the API responds with `404` for the note (not a successful update under the wrong customer) and does not modify any note

### Requirement: Distinct not-found errors for customer vs note
On note update (and other note collection operations where applicable), the system MUST distinguish an unknown customer from an unknown or customer-mismatched note in the `404` response so clients can show Customer Not Found versus Note Not Found.

#### Scenario: Unknown customer on note update
- **WHEN** a verified admin PATCHes notes for an unknown customer public id
- **THEN** the API responds with `404` whose client-facing meaning is that the customer was not found

#### Scenario: Unknown or mismatched note on note update
- **WHEN** a verified admin PATCHes a known customer with an unknown note public id, or a note that does not belong to that customer
- **THEN** the API responds with `404` whose client-facing meaning is that the note was not found

### Requirement: Admin Panel maps note update errors correctly
The Admin Customer Notes UI MUST NOT present every notes `404` as a missing customer. Save Changes failures MUST show Customer Not Found or Note Not Found appropriately, success MUST refresh the note list in place with a success notification, and Cancel MUST discard unsaved edits.

#### Scenario: Note not found shown to admin
- **WHEN** note update returns `404` indicating the note was not found
- **THEN** the UI shows a Note Not Found message and does not claim the customer is missing

#### Scenario: Customer not found shown to admin
- **WHEN** note update returns `404` indicating the customer was not found
- **THEN** the UI shows a Customer Not Found message

#### Scenario: Successful save without full page reload
- **WHEN** note update succeeds
- **THEN** the panel shows the updated body without a full page reload and shows a success notification

#### Scenario: Cancel discards draft
- **WHEN** an admin edits a note then cancels
- **THEN** no PATCH is sent and the displayed body remains the last saved value

### Requirement: Note panel uses the active customer identity
When the Admin Panel navigates from one customer profile to another, notes list and update requests MUST use the currently displayed customer’s public id and MUST NOT reuse a previous customer’s note id against a different customer.

#### Scenario: Edit after switching customers
- **WHEN** an admin opens customer A’s notes, then navigates to customer B and edits a note on B
- **THEN** the PATCH targets customer B and a note that belongs to B
