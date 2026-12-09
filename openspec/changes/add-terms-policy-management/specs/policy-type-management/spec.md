# Spec Delta

## Purpose

Verified-admin REST management of Policy Types (categories) that group Terms & Policy items for the website and mobile apps.

## ADDED Requirements

### Requirement: Verified admin Policy Type CRUD

The system SHALL expose a token-authenticated admin HTTP API for Policy Types under `/policies/types/` using `IsVerifiedAdmin`. Verified admins MUST create, list, retrieve, partially update, and delete types by `public_id`, with required `name` and unique `slug`, optional `description`, `sort_order` (default `0`), and `is_active` (default `true`).

#### Scenario: Verified admin creates a type
- **WHEN** a verified admin `POST`s `/policies/types/` with a unique `name`, unique `slug`, and optional `sort_order` / `description`
- **THEN** the system creates the type with a new `public_id` and returns `201 Created`

#### Scenario: Verified admin lists types
- **WHEN** a verified admin `GET`s `/policies/types/`
- **THEN** the system returns types ordered by `sort_order` ascending then a stable tie-breaker, including inactive types

#### Scenario: Verified admin updates a type
- **WHEN** a verified admin `PATCH`es `/policies/types/{public_id}/` with a new `name`, `slug`, `description`, `sort_order`, or `is_active`
- **THEN** the system updates the type and returns `200 OK`

#### Scenario: Verified admin deletes an empty type
- **WHEN** a verified admin `DELETE`s `/policies/types/{public_id}/` that has no policy items
- **THEN** the system deletes the type and returns `204 No Content`

#### Scenario: Delete type blocked when items exist
- **WHEN** a verified admin `DELETE`s `/policies/types/{public_id}/` that still has one or more policy items
- **THEN** the system rejects the request with `409 Conflict` or `422 Unprocessable Content` and does not delete the type

#### Scenario: Duplicate name or slug rejected
- **WHEN** a verified admin `POST`s or `PATCH`es a Policy Type with a `name` or `slug` that already exists on another type
- **THEN** the system rejects the request with a validation error

#### Scenario: Unverified or non-admin denied
- **WHEN** an anonymous user, a customer, or an unverified admin calls any `/policies/types/` write or list endpoint
- **THEN** the system denies the request (`401` or `403` as appropriate)

### Requirement: Policy Type public identifiers

Admin Policy Type retrieve, update, and delete endpoints MUST look up types by `public_id`. Client responses MUST expose `public_id` and MUST NOT expose the integer primary key as `id`.

#### Scenario: Lookup by public_id
- **WHEN** a verified admin `GET`s `/policies/types/{public_id}/` with a valid UUID
- **THEN** the system returns that type

#### Scenario: Integer path is not a public identifier
- **WHEN** a client requests a type using a sequential integer path as if it were the public identifier
- **THEN** the system MUST NOT resolve the type successfully

### Requirement: Policy Type list filters

The admin Policy Type list endpoint MUST support filtering by `is_active`, case-insensitive search on `name` (and optionally `slug`), and ordering by allowlisted fields including `sort_order`, `name`, `created_at`, and `updated_at`.

#### Scenario: Filter inactive types
- **WHEN** a verified admin `GET`s `/policies/types/?is_active=false`
- **THEN** the system returns only inactive types

#### Scenario: Search by name
- **WHEN** a verified admin `GET`s `/policies/types/?search=রিফান্ড`
- **THEN** the system returns types whose names match the search term case-insensitively
