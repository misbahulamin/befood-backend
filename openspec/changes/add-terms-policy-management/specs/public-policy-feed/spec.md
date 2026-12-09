# Spec Delta

## Purpose

Unauthenticated public nested Terms & Policy catalog for the website and mobile apps — active types with published items only, including stable slugs for deep links.

## ADDED Requirements

### Requirement: Public nested Policy catalog

The system SHALL expose an unauthenticated HTTP endpoint `GET /policies/public/` that returns Policy Types together with nested Policy Items for website and mobile clients. The endpoint MUST NOT require authentication credentials. The response MUST include only active types (`is_active=true`) and, within each type, only items where `is_published` is `true`. Draft items and inactive types MUST NEVER appear in this response.

#### Scenario: Public catalog without auth
- **WHEN** an anonymous client `GET`s `/policies/public/`
- **THEN** the system returns `200 OK` with a JSON list of types, each containing a nested `items` array of published entries only

#### Scenario: Unpublished items excluded
- **WHEN** a type has both published and unpublished items
- **THEN** the public catalog response for that type includes only the published items

#### Scenario: Empty types omitted
- **WHEN** an active type has zero published items
- **THEN** that type MUST NOT appear in the public catalog response

#### Scenario: Inactive types excluded
- **WHEN** a type has `is_active=false` even if it has published items
- **THEN** that type MUST NOT appear in the public catalog response

#### Scenario: Deterministic ordering
- **WHEN** the public catalog is returned
- **THEN** types are ordered by `sort_order` ascending (stable tie-breaker) and nested items are ordered by `sort_order` ascending (stable tie-breaker)

#### Scenario: No draft leakage in payload
- **WHEN** the public catalog is returned
- **THEN** nested item objects MUST NOT include draft titles or draft content, and MUST NOT expose admin-only audit fields that would leak unpublished state

### Requirement: Public Policy response contract

Each type object in the public catalog MUST include at least `public_id`, `name`, `slug`, `sort_order`, and `items`. Each nested item MUST include at least `public_id`, `title`, `content`, and `sort_order`. The public API MUST NOT expose integer database primary keys as `id`.

#### Scenario: Public shape includes identifiers and copy
- **WHEN** a client receives a non-empty public catalog
- **THEN** each type and item entry includes `public_id` and the display fields needed to render Terms & Policy pages

#### Scenario: Slug available for deep links
- **WHEN** a client receives a public type object
- **THEN** the object includes a stable `slug` suitable for section anchors and legacy URL redirects

### Requirement: Public Policy documentation

The change MUST ship frontend-facing documentation describing the public endpoint path, lack of authentication, nested JSON examples, ordering, empty-state behavior, rich-text rendering guidance, and slug-based deep-link / redirect guidance for legacy Privacy Policy and Terms URLs.

#### Scenario: Frontend public doc present
- **WHEN** the change is implemented
- **THEN** `policies/docs/frontend/policy-public.md` documents the public contract with request/response examples
