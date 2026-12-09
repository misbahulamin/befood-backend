# Spec Delta

## Purpose

Gives verified admins an auditable CRM note history on each customer profile, including append of new notes and in-place edit of existing notes with last-editor metadata and retained prior bodies.

## ADDED Requirements

### Requirement: Verified admins can list customer notes by public UUID
The system SHALL expose `GET /api/v1/web/customers/{public_id}/notes/` for verified admins, return only that customer's notes newest-first by created time, and use the standard paginated `count` / `next` / `previous` / `results` shape.

#### Scenario: Customer has notes
- **WHEN** a verified admin requests notes for a valid customer public UUID that has one or more notes
- **THEN** the response returns those notes newest-first with each note’s public id, body, created-by display name, created-at, and last-edit fields when the note has been updated

#### Scenario: Customer has no notes
- **WHEN** a verified admin requests notes for a valid customer public UUID with an empty history
- **THEN** the response returns a successful empty page (`results` is an empty list)

#### Scenario: Customer public UUID is unknown
- **WHEN** notes are requested for an unknown customer public UUID
- **THEN** the API responds with `404` and does not create an empty customer

#### Scenario: Notes request is unauthorized
- **WHEN** an unauthenticated or non-verified-admin client requests notes
- **THEN** the API responds with `401` or `403` and does not expose note bodies

### Requirement: Verified admins can append a customer note
The system SHALL expose `POST /api/v1/web/customers/{public_id}/notes/` for verified admins, require a non-empty trimmed body within the documented max length, persist a new note with Created By and Created At, and SHALL NOT replace any existing note.

#### Scenario: Administrator adds a note
- **WHEN** a verified admin posts a valid note body for a valid customer public UUID
- **THEN** the API creates a new note, returns `201` with the note payload, and leaves all prior notes unchanged

#### Scenario: Note body is blank or whitespace-only
- **WHEN** a verified admin posts an empty or whitespace-only body
- **THEN** the API responds with `400` validation error and does not create a note

#### Scenario: Note body exceeds max length
- **WHEN** a verified admin posts a body longer than the documented maximum
- **THEN** the API responds with `400` validation error and does not create a note

#### Scenario: Append is unauthorized
- **WHEN** an unauthenticated or non-verified-admin client posts a note
- **THEN** the API responds with `401` or `403` and does not create a note

### Requirement: Verified admins can update an existing customer note in place
The system SHALL expose `PATCH /api/v1/web/customers/{customer_public_id}/notes/{note_public_id}/` for verified admins, update that note’s body in place without creating a duplicate note row, and leave the note’s original creator and creation time unchanged.

#### Scenario: Administrator updates latest note
- **WHEN** a verified admin PATCHes a valid non-empty body for the newest note of a customer
- **THEN** the API returns `200` with the updated body, preserves `created_by` and `created_at`, sets last-updated-by and last-updated-at from the acting admin, and does not insert a second note row

#### Scenario: Administrator updates a history note
- **WHEN** a verified admin PATCHes a valid body for an older note that is not the newest by created time
- **THEN** the API updates that note in place, the note remains in its original creation order, and it does not become the latest note solely because it was edited

#### Scenario: Admin updates another admin’s note
- **WHEN** a verified admin PATCHes a note originally created by a different verified admin
- **THEN** the API accepts the update and records the acting admin as last updater while keeping the original creator

#### Scenario: Update body is blank or whitespace-only
- **WHEN** a verified admin PATCHes an empty or whitespace-only body
- **THEN** the API responds with `400` validation error and leaves the note body unchanged

#### Scenario: Update body exceeds max length
- **WHEN** a verified admin PATCHes a body longer than the documented maximum
- **THEN** the API responds with `400` validation error and leaves the note body unchanged

#### Scenario: Note or customer is unknown
- **WHEN** a verified admin PATCHes a note public id that does not belong to the given customer, or either public id is unknown
- **THEN** the API responds with `404` and does not create or modify notes

#### Scenario: Update is unauthorized
- **WHEN** an unauthenticated or non-verified-admin client PATCHes a note
- **THEN** the API responds with `401` or `403` and the note remains unchanged

### Requirement: Note edits retain prior body content for audit
When a note body is successfully updated, the system MUST persist a revision record capturing at least the previous body, the editor, and the edit timestamp so prior content is not permanently lost.

#### Scenario: Successful edit creates a revision
- **WHEN** a verified admin successfully updates a note body to a different value
- **THEN** a revision record is stored with the previous body, the acting admin, and the edit time, and the live note shows the new body

#### Scenario: Failed validation creates no revision
- **WHEN** a note update is rejected for validation or authorization failure
- **THEN** no revision record is created and the live note is unchanged

### Requirement: Customer notes do not support delete
The system MUST NOT provide a delete endpoint for customer notes and MUST retain every successfully created note for history.

#### Scenario: Client attempts delete of an existing note
- **WHEN** a client attempts DELETE against a customer note resource
- **THEN** the API rejects the mutation (`404` or `405`) and the note remains unchanged

#### Scenario: New note does not overwrite history
- **WHEN** a second note is successfully created for the same customer
- **THEN** both notes remain listable in newest-first creation order and the earlier note’s body and creation audit fields are unchanged

### Requirement: Admin customer profile supports editing latest and history notes
The Admin Panel Customer Notes section SHALL show an Edit control on the latest note and each history note, open an editable textarea with Save Changes and Cancel, refresh the note in place after a successful save without a full page reload, discard edits on Cancel, and show last-editor and last-edited-at text after an update.

#### Scenario: Edit latest note from the profile
- **WHEN** the administrator clicks Edit on the latest note, changes the text, and clicks Save Changes
- **THEN** the updated body appears as the latest note without a page reload, creation meta remains, and last-edited meta is shown

#### Scenario: Edit history note from the profile
- **WHEN** the administrator expands Note History, edits an older note, and saves
- **THEN** that history note shows the new body and last-edited meta, and it does not move into the latest-note position

#### Scenario: Cancel discards edits
- **WHEN** the administrator opens edit mode, changes the textarea, and clicks Cancel
- **THEN** the note returns to its previous read-only body and nothing is persisted

#### Scenario: Edit validation or auth failure
- **WHEN** save fails with `400`, `401`, `403`, `404`, or `5xx`
- **THEN** the section shows the standard admin inline or toast error and keeps the prior loaded note content visible

#### Scenario: Administrator still adds a note from the profile
- **WHEN** the administrator submits a valid note from the Add note form
- **THEN** the new note becomes the latest displayed note, prior notes remain in history, and existing edit controls continue to work
