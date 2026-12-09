# Proposal

## Why

Admin Panel Customer Notes edit shows `This customer could not be found.` when Save Changes runs a `PATCH .../notes/{note_id}/` that returns `404`. List/create already succeed for the same customer, so operators cannot tell whether the customer, the note, or the route failed — and genuine note-update failures are masked as a missing customer.

## What Changes

- Harden and verify the nested notes PATCH contract so a valid customer + note public UUID updates the existing note row (no duplicate) for latest and history notes alike.
- Return **distinct** `404` payloads for unknown customer vs unknown/mismatched note (no generic “Not found” that clients remap to customer-only copy).
- Fix Admin Panel notes error mapping so note update/list failures do not always show the customer-not-found string; show Customer Not Found vs Note Not Found (and keep success toast + in-place refresh without full page reload).
- Keep create/list UX, creation order, `created_by` / `created_at`, and UI design unchanged; still stamp `updated_by` / `updated_at` and revision rows on content change.
- Add/adjust backend and frontend tests covering wrong-customer note scope, unknown note id, and the corrected user-facing messages.
- Confirm end-to-end that PATCH returns `200` and the DB row is updated before calling the work done.

## Capabilities

### New Capabilities

- `admin-customer-notes`: Admin CRM notes on a customer profile — list/append/edit behavior with customer-scoped note updates, distinct not-found errors, and Admin Panel latest/history edit UX (extends the unfinished main-spec coverage from `add-customer-notes-edit`).

### Modified Capabilities

- (none under `openspec/specs/`; `admin-customer-notes` is not archived into main specs yet.)

## Impact

- **Backend (`befood-backend`):** `AdminCustomerViewSet.note_detail` 404 messaging, optional lookup helpers, `user_management/tests/test_admin_customer_notes.py`, docs under `user_management/docs/`.
- **Frontend (`befood-frontend` sibling):** `AdminCustomerNotesPanel` / `getCustomerErrorMessage` (or notes-specific mapper), hooks/API tests; remount/reset notes panel state when `customerPublicId` changes if stale edit state is possible.
- **Prior change:** `openspec/changes/add-customer-notes-edit` is already task-complete; this change is the follow-up bugfix, not a reopen of that change.
- **Auth:** unchanged `IsVerifiedAdmin`; any verified admin may edit any note on the scoped customer.
