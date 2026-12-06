# Spec Delta

## ADDED Requirements

### Requirement: Send endpoint supports operational delivery area filters

The send endpoint MUST accept the following additional filter keys inside `target.filters` when `target.type` is `filter`:

- `zone_public_ids` — a non-empty ordered or unordered list of `DeliveryZone.public_id` UUID strings
- `location_public_ids` — a non-empty list of `DeliveryLocation.public_id` UUID strings
- `sub_location_public_ids` — a non-empty list of `DeliverySubLocation.public_id` UUID strings

Each key MUST accept at most 100 UUID strings. Each entry MUST be a valid UUID string. Blank strings and non-list values MUST be rejected with `400 Bad Request`. Unknown filter keys MUST continue to be rejected.

Resolution semantics:

- Multiple values within one area level MUST be combined with OR (a customer matching any selected zone, location, or sub-location at that level).
- The three area levels MUST be combined with AND with each other and with the existing allowlisted filters (`is_active`, `is_email_verified`, `registered_from`, `registered_to`, `has_active_subscription`, `has_wallet`, `service_area_public_id`).
- A customer's `delivery_sub_location` MUST be treated as authoritative for derived location and zone. A customer without a sub-location MUST fall back to the mirrored `delivery_location` for location and zone matching.
- The system MUST validate hierarchy consistency when multiple levels are supplied:
  - every selected location MUST belong to one of the selected zones;
  - every selected sub-location MUST belong to one of the selected locations.
  Invalid hierarchies MUST be rejected with `400 Bad Request` naming the offending key.

#### Scenario: Filter by one zone

- **WHEN** an admin sends a filtered campaign with `zone_public_ids: ["<zone-uuid>"]`
- **THEN** only customers whose derived zone is that zone MUST be targeted

#### Scenario: Filter by multiple zones

- **WHEN** an admin sends a filtered campaign with multiple `zone_public_ids`
- **THEN** customers in any of the selected zones MUST be targeted

#### Scenario: Filter by location and sub-location

- **WHEN** an admin sends a filtered campaign with `location_public_ids` and/or `sub_location_public_ids`
- **THEN** only customers whose derived location or sub-location matches a selected value MUST be targeted

#### Scenario: Area filters combine with account filters

- **WHEN** an admin sends a filtered campaign with `zone_public_ids` plus `is_active: true` and `has_wallet: true`
- **THEN** a customer MUST match the area filter AND being active AND having a wallet to be targeted

#### Scenario: Legacy customer without sub-location

- **WHEN** a customer has no `delivery_sub_location` but has a mirrored `delivery_location` in a selected zone or location
- **THEN** that customer MUST still match the zone or location filter

#### Scenario: Sub-location is authoritative over mirrored location

- **WHEN** a customer has a `delivery_sub_location` under a different zone than a stale mirrored `delivery_location`
- **THEN** the derived zone from the sub-location MUST be used for filtering

#### Scenario: Inconsistent hierarchy rejected

- **WHEN** an admin supplies a location that does not belong to any selected zone
- **THEN** the system responds `400 Bad Request` and identifies `location_public_ids`

#### Scenario: Oversized area list rejected

- **WHEN** an admin supplies more than 100 values in `zone_public_ids`
- **THEN** the system responds `400 Bad Request`

### Requirement: Admin can preview audience count before sending

The system SHALL expose `POST /api/v1/web/notifications/preview/` restricted to `IsVerifiedAdmin`. The request body MUST contain a `target` object using the same shape and validation as the send endpoint. The response MUST include:

- `eligible_count` — the number of customer accounts that resolve from the target
- `target_type` — the normalized target type (`single_user`, `selected_users`, `filtered_users`, or `all_users`)

The preview MUST be side-effect free: it MUST NOT create a `PushCampaign`, push recipients, inbox `Notification` rows, or FCM calls. Broadcast preview MUST return the count without requiring `confirm_broadcast`. Invalid targets MUST return the same `400`/`422` validation errors as send.

#### Scenario: Preview filtered audience

- **WHEN** an admin POSTs a valid filtered target to the preview endpoint
- **THEN** the response returns the same `eligible_count` that the send endpoint would use as `total_targets`

#### Scenario: Preview does not create a campaign

- **WHEN** an admin calls the preview endpoint
- **THEN** no `PushCampaign` row is created and no FCM messages are sent

#### Scenario: Preview broadcast without confirmation

- **WHEN** an admin previews `target.type = all` without `confirm_broadcast`
- **THEN** the endpoint returns the eligible count instead of raising the broadcast confirmation error

#### Scenario: Preview requires admin authentication

- **WHEN** an unauthenticated or non-admin caller POSTs to the preview endpoint
- **THEN** the system responds `401` or `403` respectively

#### Scenario: Preview rejects unknown filter keys

- **WHEN** an admin previews a target containing an unsupported filter key
- **THEN** the system responds `400 Bad Request`

### Requirement: Area filter resolution is query-efficient

Area filtering MUST be implemented with database-level joins and `IN` predicates over the existing indexed foreign keys. The implementation MUST NOT load customers into Python and filter them one by one. Audience counting MUST use a single aggregate count query over the resolved queryset. The resolver MUST NOT apply `.distinct()` unless a many-to-many join is introduced, because the delivery hierarchy joins are many-to-one.

#### Scenario: Large audience count

- **WHEN** an admin previews or sends to an area filter matching a large customer set
- **THEN** the count is computed by the database without per-customer application work

#### Scenario: No duplicate customer targeting

- **WHEN** a customer matches an area filter through the delivery hierarchy
- **THEN** that customer appears once in the resolved audience

## MODIFIED Requirements

### Requirement: Send endpoint supports four targeting modes with customer-only validation

The send endpoint MUST accept `target.type` in (`user`, `users`, `filter`, `all`). Every resolved target user MUST have a `CustomerProfile`. Users who are staff, riders, or admins MUST NOT receive customer campaign push.

Allowlisted filter keys: `is_active`, `is_email_verified`, `registered_from`, `registered_to`, `has_active_subscription`, `has_wallet`, `service_area_public_id`, `zone_public_ids`, `location_public_ids`, `sub_location_public_ids`.

#### Scenario: Send to single customer user

- **WHEN** admin posts `{"target": {"type": "user", "user_id": 123}}` and user 123 has a `CustomerProfile`
- **THEN** the campaign targets only that customer's active devices

#### Scenario: Staff user cannot be targeted

- **WHEN** admin posts `{"target": {"type": "user", "user_id": 999}}` and user 999 is a staff user without `CustomerProfile`
- **THEN** the system responds `422 Unprocessable Content` indicating the user is not a valid customer target

#### Scenario: Rider user cannot be targeted

- **WHEN** admin posts `{"target": {"type": "user", "user_id": 888}}` and user 888 has only a `RiderProfile`
- **THEN** the system responds `422 Unprocessable Content`

#### Scenario: Admin user cannot be targeted

- **WHEN** admin posts `{"target": {"type": "user", "user_id": 777}}` and user 777 has only an `AdminProfile`
- **THEN** the system responds `422 Unprocessable Content`

#### Scenario: Selected users rejects non-customer IDs

- **WHEN** admin posts `{"target": {"type": "users", "user_ids": [1, 2, 999]}}` and user 999 is not a customer
- **THEN** the system responds `422` listing invalid user IDs

#### Scenario: Send to all users requires confirmation at scale

- **WHEN** admin posts `{"target": {"type": "all"}}` and eligible count exceeds threshold without `confirm_broadcast: true`
- **THEN** the system responds `422 Unprocessable Content`

#### Scenario: Area filters accepted in filtered targeting

- **WHEN** admin posts `{"target": {"type": "filter", "filters": {"zone_public_ids": ["<uuid>"], "has_wallet": true}}}`
- **THEN** the system accepts the payload and targets only matching customers
