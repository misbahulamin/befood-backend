# Spec Delta

## Purpose

Verified-admin REST management of Policy Items (titles and rich-text policy content) under Policy Types, including publish/unpublish visibility for public clients.

## ADDED Requirements

### Requirement: Verified admin Policy Item CRUD

The system SHALL expose a token-authenticated admin HTTP API for Policy Items under `/policies/items/` using `IsVerifiedAdmin`. Verified admins MUST create, list, retrieve, partially update, and delete items by `public_id`, each tied to one type via `type_public_id`, with non-blank `title` and rich-text `content`, `is_published` (default `false`), and `sort_order` (default `0`).

#### Scenario: Verified admin creates a published item
- **WHEN** a verified admin `POST`s `/policies/items/` with `type_public_id`, `title`, `content`, and `is_published=true`
- **THEN** the system creates the item under that type and returns `201 Created`

#### Scenario: New item defaults to unpublished
- **WHEN** a verified admin `POST`s `/policies/items/` without `is_published`
- **THEN** the system stores the item with `is_published=false`

#### Scenario: Verified admin publishes via PATCH
- **WHEN** a verified admin `PATCH`es `/policies/items/{public_id}/` with `is_published=true`
- **THEN** the system updates the flag and returns `200 OK`

#### Scenario: Verified admin unpublishes via PATCH
- **WHEN** a verified admin `PATCH`es `/policies/items/{public_id}/` with `is_published=false`
- **THEN** the system updates the flag and returns `200 OK`

#### Scenario: Verified admin lists items including drafts
- **WHEN** a verified admin `GET`s `/policies/items/`
- **THEN** the system returns both published and unpublished items

#### Scenario: Filter items by type
- **WHEN** a verified admin `GET`s `/policies/items/?type_public_id={uuid}`
- **THEN** the system returns only items belonging to that type

#### Scenario: Filter items by publish flag
- **WHEN** a verified admin `GET`s `/policies/items/?is_published=true`
- **THEN** the system returns only published items

#### Scenario: Item requires an existing type
- **WHEN** a verified admin `POST`s `/policies/items/` with a missing or unknown `type_public_id`
- **THEN** the system rejects the request with a validation error

#### Scenario: Verified admin deletes an item
- **WHEN** a verified admin `DELETE`s `/policies/items/{public_id}/`
- **THEN** the system deletes the item and returns `204 No Content`

#### Scenario: Non-admin denied
- **WHEN** an anonymous user or non-admin authenticated user calls `/policies/items/`
- **THEN** the system denies the request (`401` or `403` as appropriate)

### Requirement: Policy Item public identifiers

Admin Policy Item retrieve, update, and delete endpoints MUST look up items by `public_id`. Client responses MUST expose `public_id` and `type_public_id` and MUST NOT expose integer primary keys as API `id` fields.

#### Scenario: Lookup by public_id
- **WHEN** a verified admin `GET`s `/policies/items/{public_id}/` with a valid UUID
- **THEN** the system returns that item including `type_public_id`

### Requirement: Rich text content sanitization

The system MUST sanitize Policy Item `content` on create and update so that only allowlisted HTML tags and attributes used by the shared admin rich-text editor are stored. Disallowed tags, scripts, event handlers, and unsafe URLs MUST be stripped or rejected. Blank HTML (no visible text) MUST be rejected as invalid `content`.

#### Scenario: Safe formatting preserved
- **WHEN** a verified admin saves `content` that uses allowlisted formatting (bold, italic, underline, headings, paragraphs, lists, blockquote, alignment, hyperlinks)
- **THEN** the stored content retains that allowlisted markup

#### Scenario: Unsafe HTML stripped or rejected
- **WHEN** a verified admin submits `content` containing script tags, event-handler attributes, or other non-allowlisted markup
- **THEN** the system does not persist the unsafe markup as submitted

#### Scenario: Blank rich text rejected
- **WHEN** a verified admin submits `content` that is empty or contains only empty HTML wrappers
- **THEN** the system rejects the request with a validation error

### Requirement: Publish audit fields

When a Policy Item transitions to `is_published=true`, the system MUST set `published_at` if it was previously unpublished. Admin responses MUST include `created_at`, `updated_at`, `published_at` (nullable when never published), and identifiers for `created_by` and `updated_by` when an authenticated admin performed the write.

#### Scenario: First publish sets published_at
- **WHEN** a verified admin publishes an item that was draft
- **THEN** the response includes a non-null `published_at`

#### Scenario: Unpublish keeps historical published_at
- **WHEN** a verified admin sets `is_published=false` on a previously published item
- **THEN** the item is unpublished for the public feed and `published_at` remains the last publish timestamp (or is cleared only if product design explicitly documents clearing — default: retain last value)
