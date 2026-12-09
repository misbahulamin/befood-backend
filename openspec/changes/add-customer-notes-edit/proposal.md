# Proposal

## Why

Verified admins can already append Customer Notes on the Admin Customer Detail page, but typos and outdated CRM context cannot be corrected without creating a duplicate note. Operators need in-place edit with clear last-editor metadata and retained prior content so history stays honest without inventing a new “latest” note.

## What Changes

- Add in-place edit/update for existing `CustomerAdminNote` rows (latest and history notes alike).
- Persist last updater identity and update timestamp on each edited note; keep original `created_by` / `created_at` unchanged.
- Persist revision/audit rows so previous note bodies are not permanently lost when content is overwritten.
- Expose a verified-admin PATCH endpoint for a single note under the customer notes collection.
- Extend Admin Panel Customer Notes UI with Edit/Pencil, inline textarea, Save Changes / Cancel, optimistic list refresh, and last-edited meta text.
- Keep append (POST), newest-first listing, latest-vs-history presentation, and creation order unchanged; editing must not duplicate a note or promote an older note to “latest”.
- **BREAKING (contract):** prior append-only guarantee (reject PUT/PATCH/DELETE) is replaced for PATCH only; DELETE remains unsupported.
- No note delete feature.

## Capabilities

### New Capabilities

- `admin-customer-notes`: Admin CRM notes on a customer profile — list/append (existing behavior), in-place edit with updater metadata, revision retention, permissions, and Admin Panel latest/history edit UX.

### Modified Capabilities

- (none in backend `openspec/specs/`; notes were never archived into main specs here. Frontend sibling change `admin-customer-notes` currently requires append-only and must be superseded by this change’s delta when implementing.)

## Impact

- **Backend (`befood-backend`):** `user_management.models.CustomerAdminNote` (+ new revision model), migration, `AdminCustomerViewSet` notes actions/serializers, new service for update+revision, tests in `user_management/tests/test_admin_customer_notes.py`, backend/frontend docs under `user_management/docs/`.
- **Frontend (`befood-frontend` sibling):** `AdminCustomerNotesPanel`, `adminCustomerApi`, hooks/types/tests; update or archive conflicting OpenSpec `openspec/changes/admin-customer-notes` append-only requirement.
- **Auth:** same `IsVerifiedAdmin` gate; any verified admin may edit another admin’s note.
- **Clients:** Admin web only (`/api/v1/web/customers/...`); no mobile/customer surface.
