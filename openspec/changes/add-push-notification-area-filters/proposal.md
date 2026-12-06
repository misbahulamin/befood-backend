# Proposal: Add Delivery Area Filters to Admin Push Notifications

## Why

Today a verified admin composing a push campaign can target customers by account status, email verification, active subscription, wallet presence, registration date, and Service Area. There is no way to target the operational delivery hierarchy that the business actually runs on: `DeliveryZone` → `DeliveryLocation` → `DeliverySubLocation`.

Operationally this forces admins to either:
- hand-pick customers from the multi-user picker with no area awareness, or
- broadcast to everyone, which creates noise and support load.

The hierarchy data already exists. `CustomerProfile.delivery_sub_location` is the authoritative operational stop, and `CustomerProfile.delivery_location` is a mirrored parent fallback. The admin customer directory already supports single-value `zone_public_id`, `location_public_id`, and `sub_location_public_id` filters. Push notification targeting does not expose or resolve any of them, and it has no live audience preview.

This change closes that gap end-to-end: backend filtering, a preview/count API, and the admin frontend UI.

## What Changes

### Backend
- Extend the push targeting filter allowlist with multi-value area filters:
  - `zone_public_ids`
  - `location_public_ids`
  - `sub_location_public_ids`
- Resolve area filters against the existing delivery hierarchy:
  - multiple values within one level are OR-ed;
  - different levels and existing filters are AND-ed;
  - hierarchy consistency is validated (a selected location must belong to a selected zone, a selected sub-location must belong to a selected location);
  - a customer's sub-location is authoritative; legacy customers without a sub-location fall back to the mirrored `delivery_location`.
- Add a side-effect-free audience preview endpoint:
  - `POST /api/v1/web/notifications/preview/`
  - accepts the same `target` shape as send;
  - returns the eligible customer count (and resolved target type);
  - creates no campaign, sends no FCM, and writes no inbox rows.
- Keep single-user, multi-user, filter, and broadcast targeting intact, including the broadcast confirmation threshold.
- Add backend tests for single/multi area filters, combined filters, hierarchy validation, legacy fallback, and preview parity with send.

### Frontend (BeFood Admin Panel)
- Add three Audience filter controls to the push notification send page:
  - Delivery zone (multi-select)
  - Location (multi-select, dependent on selected zones)
  - Sub-location (multi-select, dependent on selected locations)
- Dependent behavior:
  - selecting zones narrows the available locations;
  - selecting locations narrows the available sub-locations;
  - changing a parent prunes child selections that are no longer valid.
- Extend the TypeScript filter payload, Zod schema, and send-payload builder with the three new keys.
- Wire the live audience preview:
  - debounced preview call whenever a valid target is configured;
  - the count appears in the existing preview card and confirm modal;
  - loading and error states are visible.
- Add frontend unit tests for schema/payload, dependent pruning, and preview behavior.
- Update admin push notification frontend and backend documentation.

## Impact

- Backend code: `notifications/services/notification_filter.py`, `notifications/api/admin_notification_views.py`, `notifications/api/admin_notification_serializers.py`, `notifications/api/web_urls.py`, `notifications/api/openapi.py`, `notifications/tests/`.
- Frontend code: `src/features/admin/types/pushNotificationTypes.ts`, `src/features/admin/schemas/pushNotificationSchemas.ts`, `src/features/admin/components/push/`, `src/features/admin/api/adminPushNotificationApi.ts`, `src/features/admin/hooks/`, `src/features/admin/pages/AdminPushNotificationCreatePage.tsx`, related tests and docs.
- Database: no schema migration. Uses existing `DeliveryZone`, `DeliveryLocation`, `DeliverySubLocation`, and `CustomerProfile` foreign keys.
- APIs: one new preview endpoint; existing send/list/detail contracts remain backward compatible.
- Behavior: new filters are additive; existing filter-only, single-user, multi-user, and broadcast flows keep working unchanged.

## Assumptions

- Area filters are AND-ed with existing filters and with each other; multiple selections inside one level are OR-ed. This matches the dependent-dropdown intent: widening a level targets more customers, while choosing a child level narrows the audience.
- The preview count is the number of eligible customer accounts matching the target, not the number of active device tokens. Delivery-time skip/fail behavior (`push_enabled`, missing devices) is unchanged.
- `service_area_public_id` (GPS Service Area) remains a separate, independent single-value filter.
- Limits: at most 100 public IDs per area list, each a valid UUID string.

## Non-Goals

- No GPS radius, polygon, or map-based audience selection.
- No new delivery hierarchy models or migrations.
- No scheduled/recurring campaigns.
- No change to customer-inbox generation or FCM dispatch semantics.
- No change to the existing admin customer directory filters.
