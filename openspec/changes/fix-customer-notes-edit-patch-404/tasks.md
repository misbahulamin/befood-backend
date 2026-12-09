# Tasks

## 1. Backend audit and distinct 404s

- [x] 1.1 Confirm `note_detail` route registration (`web_customers:admin-customer-note-detail`), queryset scope (`customer` + `note.public_id`), and that PATCH does not create a new note — verify with URL reverse smoke and existing notes tests still green
- [x] 1.2 Change note-miss / cross-customer miss responses on PATCH to an explicit note-not-found `detail` (keep customer miss as customer 404) — verify API tests assert different `detail` (or documented code) for unknown customer vs unknown/mismatched note
- [x] 1.3 Extend `user_management/tests/test_admin_customer_notes.py` for distinct 404 messaging and regression of in-place update + revision + creation order — verify `python manage.py test user_management.tests.test_admin_customer_notes` passes
- [x] 1.4 Update `user_management/docs/backend/admin-customer-notes.md` (and frontend contract notes if needed) for the distinct 404 wording — verify docs show example PATCH 404 bodies for customer vs note

## 2. Frontend notes error mapping and customer switch safety

- [x] 2.1 Replace notes mutation `404` handling so it no longer always uses `getCustomerErrorMessage`; map note-not-found vs customer-not-found explicitly — verify unit/component tests assert Note Not Found vs Customer Not Found copy
- [x] 2.2 Remount or reset `AdminCustomerNotesPanel` edit state when `customerPublicId` changes (`key` or effect) — verify switching customers clears edit draft and PATCH uses the active customer + note ids
- [x] 2.3 Keep success path: invalidate notes query, toast success, no full-page reload; Cancel discards draft — verify existing success/cancel behavior still covered by tests or a short manual checklist
- [x] 2.4 Run frontend typecheck/tests for touched admin customer notes files — verify relevant vitest/typecheck commands pass

## 3. Live PATCH verification

- [x] 3.1 Against a running backend with current code: create a note, PATCH it, confirm HTTP `200`, DB row updated (same `public_id`, new body, `updated_*` set, revision when body changed) — verify with API client or admin UI Save Changes plus DB/admin inspection
- [x] 3.2 Exercise invalid customer id, invalid note id, cross-customer note id, and unauthorized caller — verify UI/API show the correct Customer Not Found / Note Not Found / auth errors without generic masking

## Workflow follow-up

- Archive this change after backend and frontend review requirements are satisfied.
- Sync `admin-customer-notes` into main `openspec/specs/` when archiving (with `add-customer-notes-edit` if still open for archive).
