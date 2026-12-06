# Tasks: Delivery Area Filters for Admin Push Notifications

## 1. Backend filter contract and resolver

- [x] 1.1 In `notifications/services/notification_filter.py`, add `zone_public_ids`, `location_public_ids`, and `sub_location_public_ids` to `PUSH_FILTER_ALLOWLIST`.
- [x] 1.2 Add `_parse_public_id_list(value, *, field, max_items=100)` that rejects non-list values, blank entries, non-UUID strings, and lists longer than 100 with field-scoped `ValidationError`.
- [x] 1.3 Add `_validate_delivery_hierarchy(zone_ids, location_ids, sub_location_ids)`:
  - [x] ensure every selected location belongs to a selected zone when zones are provided;
  - [x] ensure every selected sub-location belongs to a selected location when locations are provided;
  - [x] ensure every selected sub-location belongs to a selected zone when zones are provided;
  - [x] raise `ValidationError` naming the offending filter key.
- [x] 1.4 Add `_apply_delivery_area_filters(queryset, filters)` that pops the three area keys, validates them, and applies:
  - [x] zone filter with OR between derived sub-location zone and legacy mirrored location zone;
  - [x] location filter with OR between derived sub-location location and legacy mirrored location;
  - [x] sub-location filter with `delivery_sub_location__public_id__in`.
- [x] 1.5 Call `_apply_delivery_area_filters` in `resolve_target_users` for `target.type == 'filter'` before `_filters_to_querydict`, keeping `service_area_public_id` behavior unchanged.
- [x] 1.6 Confirm `_filters_to_querydict` never receives list values (area keys are popped first).
- [x] 1.7 Ensure no `.distinct()` is added and the final `User` queryset construction is unchanged.

## 2. Backend preview endpoint

- [x] 2.1 Add `PushCampaignPreviewSerializer` in `notifications/api/admin_notification_serializers.py` with `target = PushCampaignTargetSerializer()`.
- [x] 2.2 Add `AdminPushAudiencePreviewView(APIView)` in `notifications/api/admin_notification_views.py`:
  - [x] permission `IsVerifiedAdmin`;
  - [x] validate the target;
  - [x] resolve `eligible_count` via `count_eligible_users`;
  - [x] return `{ "eligible_count": <int>, "target_type": "<mapped type>" }`;
  - [x] create no campaign, no recipients, no inbox rows, and no FCM calls;
  - [x] bypass broadcast confirmation.
- [x] 2.3 Register `path('preview/', AdminPushAudiencePreviewView.as_view(), name='admin-push-preview')` in `notifications/api/web_urls.py` before the router include.
- [x] 2.4 Add `@extend_schema` docs in `notifications/api/openapi.py` or the view for the preview endpoint, including request/response examples and 400/401/403 responses under the `Admin Notifications` tag.
- [x] 2.5 Add a preview request example constant to `notifications/api/openapi.py` if the module follows that pattern.

## 3. Backend tests

- [x] 3.1 Create `notifications/tests/test_admin_push_area_filters.py` (or extend `test_admin_push_notifications.py`) with fixtures for zones, locations, sub-locations, and customers assigned at each level.
- [x] 3.2 Test single-zone filter targets only customers in that zone.
- [x] 3.3 Test multi-zone filter targets the union of customers in those zones.
- [x] 3.4 Test location and sub-location filters, including multiple values.
- [x] 3.5 Test combined area + `is_active` + `has_wallet` + `has_active_subscription` filters (AND semantics).
- [x] 3.6 Test a legacy customer with no sub-location but a mirrored location matches location/zone filters.
- [x] 3.7 Test that the authoritative sub-location wins over a stale mirrored location.
- [x] 3.8 Test hierarchy validation returns `400` for a location outside the selected zones and a sub-location outside the selected locations.
- [x] 3.9 Test list validation: non-list value, blank entry, malformed UUID, and more than 100 entries.
- [x] 3.10 Test the preview endpoint:
  - [x] unauthenticated → `401`; non-admin → `403`;
  - [x] filtered target returns `eligible_count` equal to `PushCampaign.total_targets` from an identical send;
  - [x] broadcast preview returns a count without confirmation;
  - [x] no `PushCampaign` or `Notification` rows are created.
- [x] 3.11 Run `python manage.py test notifications` and fix failures.

## 4. Frontend types, schema, and payload

- [x] 4.1 Extend `PushNotificationFilterPayload` in `src/features/admin/types/pushNotificationTypes.ts` with `zone_public_ids?: string[]`, `location_public_ids?: string[]`, `sub_location_public_ids?: string[]`.
- [x] 4.2 Add a preview response type `PushAudiencePreview = { eligible_count: number; target_type: PushTargetType }` (or mapped backend target type) to the same types file.
- [x] 4.3 Extend the Zod `filterSchema` in `src/features/admin/schemas/pushNotificationSchemas.ts` with `z.array(z.string().uuid()).max(100).optional()` for each new key.
- [x] 4.4 Update the `target_mode === 'filter'` super-refine so non-empty area arrays count as a valid filter criterion.
- [x] 4.5 Update `buildSendPayloadFromCompose` to copy non-empty `zone_public_ids`, `location_public_ids`, and `sub_location_public_ids` into the target filters.
- [x] 4.6 Add schema/payload unit tests in `pushNotificationSchemas.test.ts`.

## 5. Frontend dependent multi-select UI

- [x] 5.1 Add a reusable `MultiSelect` component under `src/features/admin/components/push/` (checkbox list with selected chips, disabled/loading states).
- [x] 5.2 Extend `listAllAdminDeliveryLocations` / `useAllAdminDeliveryLocations` so it can fetch all active locations without requiring `zone_public_id`, or add a dedicated `useAllActiveAdminDeliveryLocations` hook.
- [x] 5.3 Add an equivalent all-active sub-locations hook for `useAdminDeliverySubLocations` / `listAllAdminDeliverySubLocations`.
- [x] 5.4 Add the three multi-selects to `PushNotificationFilterTarget.tsx`:
  - [x] zone options from active zones;
  - [x] location options filtered to selected zones;
  - [x] sub-location options filtered to selected locations;
  - [x] location/sub-location controls disabled until their parent selection exists.
- [x] 5.5 Implement pruning when a parent selection changes (remove orphaned child selections).
- [x] 5.6 Preserve the existing Service Area filter and all tri-state/date filters.
- [x] 5.7 Add component tests for dependent options and pruning.

## 6. Frontend live preview integration

- [x] 6.1 Add `previewPushAudience(target)` to `src/features/admin/api/adminPushNotificationApi.ts` calling `POST /api/v1/web/notifications/preview/`.
- [x] 6.2 Add `usePushAudiencePreview(target, enabled)` in `src/features/admin/hooks/useAdminPushNotifications.ts` with a stable target key and debounce.
- [x] 6.3 In `AdminPushNotificationCreatePage.tsx`, build a `previewTarget` for the active mode and feed `eligible_count` into `PushNotificationPreviewCard` and `PushNotificationConfirmSendModal` via `targetCount`.
- [x] 6.4 Skip the preview call when the target is invalid (no user, no filter criterion, invalid hierarchy).
- [x] 6.5 Render loading, empty, and non-blocking error states; never show a stale count after a target change.
- [x] 6.6 Add tests for preview enable/disable and count display.

## 7. Documentation

- [x] 7.1 Update `notifications/docs/backend/admin-push-notifications.md` with the new filter keys, combination semantics, hierarchy validation, preview endpoint, and examples.
- [x] 7.2 Update `docs/admin/push-notifications.md` in the frontend with the dependent multi-select workflow and preview behavior.
- [x] 7.3 Add a preview endpoint example to the OpenAPI examples.

## 8. Verification

- [x] 8.1 Run backend tests: `python manage.py test notifications`.
- [x] 8.2 Run backend lint/format checks used by the project.
- [x] 8.3 Run frontend typecheck: `npm run typecheck`.
- [x] 8.4 Run frontend tests: `npm test`.
- [ ] 8.5 Manually verify end-to-end:
  - [ ] select multiple zones, locations, and sub-locations;
  - [ ] confirm the preview count changes and matches the campaign `total_targets`;
  - [ ] send a test campaign and confirm only customers in the selected areas receive it;
  - [ ] confirm single-user, multi-user, existing filter-only, and broadcast flows still work.
