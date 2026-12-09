# Tasks

## 1. Data model and migration

- [x] 1.1 Add nullable `updated_by` / `updated_at` on `CustomerAdminNote` and create `CustomerAdminNoteRevision` (FK to note, previous `body`, `edited_by`, `edited_at`, index on note + `-edited_at`) — verify migration applies cleanly on a local DB and existing notes remain listable with null updater fields
- [x] 1.2 Register the revision model (and note if useful) in Django admin as read-focused — verify both models appear and revision rows are inspectable

## 2. Backend update service and API

- [x] 2.1 Implement `update_customer_admin_note` in `user_management/services/` (trim/validate body max 4000, atomic revision+update, skip revision when body unchanged, never mutate `created_by`/`created_at`) — verify service unit tests cover happy path, blank body, same-body no-revision, and cross-admin editor
- [x] 2.2 Extend note serializers with `updated_by` / `updated_at` and an update serializer for `body`; keep create/list fields backward compatible — verify serializer tests or API responses include null updater fields for never-edited notes
- [x] 2.3 Add `PATCH .../customers/{customer_public_id}/notes/{note_public_id}/` on `AdminCustomerViewSet` (customer-scoped lookup, `IsVerifiedAdmin`, OpenAPI) and keep DELETE unsupported — verify route resolves in schema/URL reverse and DELETE still returns 404/405
- [x] 2.4 Extend `user_management/tests/test_admin_customer_notes.py` for PATCH success (latest + history order preserved), other-admin editor, 400 empty/too-long, 401/403, 404 wrong customer/note, revision created, create/list regression — verify the notes test module passes
- [x] 2.5 Document list/create/update contracts, revision retention, and permissions in `user_management/docs/backend/` and `user_management/docs/frontend/` — verify docs show request/response examples for PATCH and state that edit does not change latest ordering

## 3. Frontend Admin Notes edit UI (`befood-frontend` sibling)

- [x] 3.1 Extend `AdminCustomerNote` types and add `updateAdminCustomerNote` + hook that PATCHes and invalidates notes queries — verify API/hook unit tests cover success and error paths
- [x] 3.2 Update `AdminCustomerNotesPanel` with Pencil edit on latest and history rows, inline textarea, Save Changes / Cancel, last-edited meta, and no full-page reload — verify component tests or manual checklist: edit latest, edit history (stays in history), cancel discards, add-note still works
- [x] 3.3 Align sibling OpenSpec/docs under `befood-frontend/openspec/changes/admin-customer-notes` (remove append-only PATCH rejection) with this change’s contract — verify the frontend change artifacts no longer require rejecting PATCH
- [x] 3.4 Run frontend typecheck/tests for touched admin customer notes files — verify `npm run typecheck` and relevant tests pass

## 4. Cross-check integration

- [x] 4.1 Manually or via API+UI checklist: add note, edit latest, edit history, confirm creation order / latest unchanged, revision rows exist, unauthorized blocked, empty body rejected — verify no regression vs prior list/create behavior

## Workflow follow-up

- Archive this change after backend and frontend review/merge requirements are satisfied.
- Sync `admin-customer-notes` into main `openspec/specs/` when archiving.
