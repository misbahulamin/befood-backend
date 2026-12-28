# Unassigned delivery digest — Admin deep links (frontend)

## Summary

Backend digest emails link each customer **name** to Admin Customer 360 with the
delivery-assignment tab selected. Links are absolute URLs built from `FRONTEND_URL`.
They are **not** authentication tokens.

## URL shape

```text
{FRONTEND_URL}/admin/customers/{public_id}?tab=delivery
```

Example:

```text
https://www.befood.com.bd/admin/customers/3fa85f64-5717-4562-b3fc-2c963f66afa6?tab=delivery
```

| Part | Meaning |
|------|---------|
| `/admin/customers/{public_id}` | Existing Admin Customer 360 detail route |
| `?tab=delivery` | Open / focus the delivery assignment UI (zone / location / sub-location) |

If the SPA already uses a different tab key, align with backend
`ASSIGNMENT_TAB_QUERY` in `delivery_zones.services.unassigned_digest` (currently
`tab=delivery`) or ask backend to match the live FE key.

## Auth / permissions

1. Unauthenticated admin → redirect to login, then **return to the same deep-link URL**.
2. Authenticated non-admin → keep existing 403 / denied UX (do not grant access from the email link).
3. Assignment still goes through existing APIs (e.g.
   `PATCH /api/v1/web/customers/{public_id}/delivery-location/`) with verified-admin
   permissions.

## FE work checklist

- [ ] Honor `?tab=delivery` on Customer 360 (or document the actual key if different).
- [ ] Preserve query string across login redirect (post-login return).
- [ ] Do not treat the email URL as a capability token.
