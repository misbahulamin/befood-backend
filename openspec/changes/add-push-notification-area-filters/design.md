# Design: Delivery Area Filters for Admin Push Notifications

## Context

### Backend

Admin push campaigns are created by `notifications.services.notification_sender.create_campaign`, which:

1. normalizes the target via `normalize_target_config`;
2. validates broadcast scale via `_ensure_broadcast_confirmed` / `count_eligible_users`;
3. resolves customers via `resolve_target_users` in `notifications/services/notification_filter.py`;
4. builds device/recipient rows via `resolve_delivery_targets`;
5. creates the campaign and dispatches FCM asynchronously.

`resolve_target_users` currently supports `user`, `users`, `filter`, and `all`. For `filter` it:

- rejects unknown keys against `PUSH_FILTER_ALLOWLIST` (`is_active`, `is_email_verified`, `registered_from`, `registered_to`, `has_active_subscription`, `has_wallet`, `service_area_public_id`);
- handles `service_area_public_id` with a dedicated helper;
- forwards the remaining keys to `user_management.services.admin_customer.apply_customer_list_filters`.

`apply_customer_list_filters` already understands single-value `zone_public_id`, `location_public_id`, and `sub_location_public_id`, using this hierarchy rule:

- sub-location is authoritative;
- location and zone are derived from `delivery_sub_location__location` / `...__location__zone`;
- legacy customers without a sub-location fall back to the mirrored `delivery_location` and `delivery_location__zone`.

The admin customer list already uses these single-value filters, but the push allowlist blocks them and there is no multi-value support and no preview API.

Data model:

- `delivery_zones.models.DeliveryZone` ← `DeliveryLocation.zone` ← `DeliverySubLocation.location`
- `CustomerProfile.delivery_sub_location` (FK, authoritative)
- `CustomerProfile.delivery_location` (FK, mirrored parent fallback)
- all three models use `PublicIdMixin`, so UUID `public_id` values are stable API identifiers.

### Frontend

The admin send page is `AdminPushNotificationCreatePage`. The Filter tab renders `PushNotificationFilterTarget`, which currently exposes tri-state booleans, date inputs, and a single Service Area dropdown. Filter values flow through:

- `PushNotificationFilterPayload` in `types/pushNotificationTypes.ts`
- the Zod `filterSchema` in `schemas/pushNotificationSchemas.ts`
- `buildSendPayloadFromCompose` in the same schema file
- `sendPushNotification` in `api/adminPushNotificationApi.ts`

The preview card and confirm modal already accept a `targetCount` prop, but the page only computes it for single-user and multi-user modes.

Delivery hierarchy list APIs already exist and are used by the admin delivery zones and customer pages:

- `GET /api/v1/web/delivery-zones/` (supports `status`, `page`, `page_size`)
- `GET /api/v1/web/delivery-locations/` (supports `zone_public_id`, `status`, pagination)
- `GET /api/v1/web/delivery-sub-locations/` (supports `location_public_id`, `zone_public_id`, `status`, pagination)
- React Query hooks `useAdminDeliveryZones`, `useAdminDeliveryLocations`, `useAdminDeliverySubLocations`, plus `listAll…` helpers.

## Goals / Non-Goals

### Goals

- Target customers by one or more delivery zones, locations, and sub-locations from the push campaign filter tab.
- Keep the existing filter modes and semantics backward compatible.
- Provide a single, trustworthy audience count before sending.
- Use database-level filtering and counting that scales to a large customer base.

### Non-Goals

- GPS radius/polygon targeting or map drawing.
- New delivery hierarchy models or migrations.
- Scheduled or recurring campaigns.
- Changing FCM dispatch, inbox generation, skip/fail, or broadcast confirmation behavior.
- Reworking the admin customer directory filters.

## Decisions

### 1. Filter contract uses list-valued keys

New filter keys:

```json
{
  "zone_public_ids": ["<uuid>", "<uuid>"],
  "location_public_ids": ["<uuid>"],
  "sub_location_public_ids": ["<uuid>", "<uuid>"]
}
```

Rationale:

- Lists express multi-select without overloading comma-separated strings.
- The send payload is JSON, so lists are natural; no URL encoding constraints.
- Existing single-value `service_area_public_id` remains unchanged.

Validation:

- each key must be a list (not a string) of 1–100 entries;
- each entry must be a valid UUID string;
- blank entries are rejected;
- hierarchy consistency is validated when multiple levels are present.

The existing `PushCampaignTargetSerializer.filters` field is a `DictField(child=JSONField())`, so list values pass through. The resolver performs the semantic validation.

### 2. Combination semantics: OR within a level, AND across levels and existing filters

- `zone_public_ids` is a set: customer derived zone ∈ selected zones.
- `location_public_ids` is a set: customer derived location ∈ selected locations.
- `sub_location_public_ids` is a set: customer sub-location ∈ selected sub-locations.
- Area levels are AND-ed together, and AND-ed with all existing filters.

This matches the dependent dropdown UX: turning on more zones widens the audience; selecting a child level narrows it. It also keeps the query plan simple and deterministic.

Hierarchy validation prevents contradictory selections:

- selected locations must all belong to selected zones (when both present);
- selected sub-locations must all belong to selected locations (when both present);
- selected sub-locations must all belong to selected zones (when all three present).

Rejections use field-scoped validation errors, e.g.:

```json
{"target": {"filters": {"location_public_ids": ["Location does not belong to a selected zone."]}}}
```

### 3. Resolver implementation mirrors the customer directory hierarchy

In `notifications/services/notification_filter.py`:

1. Add the three keys to `PUSH_FILTER_ALLOWLIST`.
2. Add a dedicated `_apply_delivery_area_filters(queryset, filters)` helper that:
   - pops the three keys before `_filters_to_querydict`;
   - validates UUID strings, list size, and hierarchy;
   - applies zone filter:
     ```python
     queryset.filter(
         Q(delivery_sub_location__location__zone__public_id__in=zone_ids)
         | Q(
             delivery_sub_location__isnull=True,
             delivery_location__zone__public_id__in=zone_ids,
         )
     )
     ```
   - applies location filter:
     ```python
     queryset.filter(
         Q(delivery_sub_location__location__public_id__in=location_ids)
         | Q(
             delivery_sub_location__isnull=True,
             delivery_location__public_id__in=location_ids,
         )
     )
     ```
   - applies sub-location filter:
     ```python
     queryset.filter(delivery_sub_location__public_id__in=sub_location_ids)
     ```
3. Keep `service_area_public_id` handled exactly as today.
4. Return `User.objects.filter(pk__in=queryset.values_list('user_id', flat=True))` unchanged.

The helper imports `DeliveryLocation` / `DeliverySubLocation` / `DeliveryZone` lazily inside the function to avoid app-loading cycles (the same pattern already used for `ServiceArea`).

### 4. Query efficiency

- All hierarchy joins are many-to-one foreign keys, so filtering does not multiply customer rows; no `.distinct()` is added.
- `IN` predicates use indexed FK columns (`delivery_sub_location_id`, `delivery_location_id`) and indexed UUID `public_id` lookups.
- `count_eligible_users` performs one `COUNT(*)` over the resolved queryset.
- Hierarchy validation uses three small `values_list` queries over the selected UUID sets, not per-customer work.
- The existing `customer_base_queryset()` `select_related` is unaffected; `.count()` does not materialize those objects.

### 5. Preview endpoint reuses the resolver

Add `AdminPushAudiencePreviewView`:

- route: `POST /api/v1/web/notifications/preview/`
- permissions: `IsVerifiedAdmin`
- request serializer: a small `PushCampaignPreviewSerializer` containing `target = PushCampaignTargetSerializer()`
- behavior:
  ```python
  target = serializer.validated_data['target']
  count = count_eligible_users(target)
  target_type = TARGET_TYPE_MAP[target['type']]
  return Response({'eligible_count': count, 'target_type': target_type})
  ```
- no campaign creation, no `on_commit`, no FCM, no inbox.

Broadcast preview must bypass `_ensure_broadcast_confirmed`; preview is a read-only count. The send endpoint keeps the existing confirmation rule.

Route registration in `notifications/api/web_urls.py` must place `path('preview/', ...)` before the router include, alongside `send/`.

OpenAPI: add `@extend_schema` with the `Admin Notifications` tag, request/response examples, and 400/401/403 responses.

### 6. Frontend data loading and dependent multi-selects

Add a reusable `MultiSelect` control (checkbox list with selected-value chips) under `src/features/admin/components/push/`. Use it for all three levels.

Data:

- Zones: `useAdminDeliveryZones({ status: 'active', page_size: 100 })`.
- Locations: fetch all active locations across pages. Extend the existing list-all hook/helper so it can run without a `zone_public_id`, or add `useAllActiveAdminDeliveryLocations()` that calls `listAllAdminDeliveryLocations({ status: 'active' })`.
- Sub-locations: same pattern with `listAllAdminDeliverySubLocations({ status: 'active' })`.

Filtering:

- zone options = active zones;
- location options = active locations whose `zone.public_id` is in selected zones (or empty when no zone is selected);
- sub-location options = active sub-locations whose `location.public_id` is in selected locations (or empty when no location is selected).

Pruning:

- on zone change, drop selected locations not under the new zone set, then drop selected sub-locations not under the remaining locations;
- on location change, drop selected sub-locations not under the new location set.

This keeps the payload consistent even if the user changes parents after making child selections.

### 7. Frontend payload and preview integration

Types and schema:

- extend `PushNotificationFilterPayload` with `zone_public_ids?: string[]`, `location_public_ids?: string[]`, `sub_location_public_ids?: string[]`;
- extend the Zod `filterSchema` with `z.array(z.string().uuid()).max(100).optional()`;
- extend `buildSendPayloadFromCompose` to copy non-empty arrays into the target filters;
- keep the existing "at least one filter criterion" super-refine, treating non-empty arrays as criteria.

Preview:

- add `previewPushAudience(target)` to `adminPushNotificationApi.ts` calling `preview/`;
- add a React Query hook (e.g. `usePushAudiencePreview(target, enabled)`) keyed by a stable serialization of the target;
- debounce target changes (e.g. 300–500 ms) and skip the call when the target is invalid (no user selected, no filter criterion, filter hierarchy invalid);
- in `AdminPushNotificationCreatePage`, compute a `previewTarget` for the current mode and pass `eligible_count` into `PushNotificationPreviewCard` and `PushNotificationConfirmSendModal` through the existing `targetCount` prop;
- show loading as "Counting…" and a non-blocking error message; never show a stale count after the target changes.

Invalidate/replace in-flight preview requests when the target changes (React Query query keys handle this).

## Risks / Trade-offs

- **Combination semantics may surprise users.** AND across levels is stricter than a union of all selected areas. The dependent dropdowns and pruning make this predictable; documentation states the rule explicitly.
- **Preview count can differ from delivered pushes.** Eligibility counts customer accounts; skip/fail happens later for disabled push or missing devices. This is existing behavior and is documented.
- **Large ID lists.** Caps of 100 per level keep queries bounded. If future hierarchies exceed that, the limit can be raised or paginated.
- **Stale dropdown data.** React Query caching can briefly show stale hierarchy data after an admin edits zones. Existing invalidation patterns on delivery mutations already cover most cases; the filter component refetches on mount.
- **Preview request volume.** Debouncing and React Query caching avoid a request per keystroke. Filter changes are discrete, so volume stays low.
- **No database migration.** The change relies entirely on existing FK indexes; no backfill or rollout ordering is required.

## Migration Plan

1. Deploy backend filter + preview endpoint first. Old clients are unaffected because the new keys are optional and the new route is additive.
2. Deploy frontend UI that uses the new keys and preview endpoint.
3. No data migration, no feature flag, and no downtime required.

Rollback: revert the frontend to the previous build; the backend additions are backward compatible and can remain deployed.

## Open Questions

- Should preview also expose a device-reachable count (`push_enabled` + active device tokens) in addition to eligible accounts? Deferred; the current contract returns eligible accounts only.
- Should the area lists be ordered by operational priority in the UI? Yes for display; ordering has no effect on filtering.
