# Design

## Context

See `proposal.md` for motivation. Today `CustomerAdminNote` is append-only (`public_id`, `customer`, `body`, `created_by`, `created_at`) with `GET/POST /api/v1/web/customers/{public_id}/notes/` on `AdminCustomerViewSet`, gated by `IsVerifiedAdmin`. “Latest” is client-side `results[0]` under newest-first `created_at` ordering. Frontend `AdminCustomerNotesPanel` lists + creates only. Sibling frontend OpenSpec still forbids PATCH. No service layer or revision table exists for notes.

## Goals / Non-Goals

**Goals:**

- In-place PATCH that updates `body` without changing creation order or creating a duplicate note.
- Store `updated_by` / `updated_at` on the live note; keep `created_by` / `created_at` immutable.
- Persist prior bodies in a revision table on each successful content change.
- Keep list/create behavior and Admin Panel latest/history presentation compatible for existing clients.
- Put update workflow in `user_management/services/` with thin views.

**Non-Goals:**

- Note delete / soft-delete.
- Admin UI for browsing full revision timelines (storage only in v1; list/detail may omit revision arrays).
- Promoting an edited older note to “latest” by bumping `created_at`.
- Customer/mobile surfaces or Support Inbox placeholder notes wiring.
- Idempotency-Key for note PATCH in v1 (same as create today).

## Decisions

### 1. Nested PATCH on the customer notes collection

- **Choice:** `PATCH /api/v1/web/customers/{customer_public_id}/notes/{note_public_id}/` as a detail `@action` (same pattern as `delivery-places/(?P<place_public_id>...)`).
- **Rationale:** Matches existing nested CRM resources; customer scope prevents cross-customer note edits by public id alone.
- **Alternatives:** Top-level `/notes/{public_id}/` (weaker customer context); PUT replace (unnecessary for single-field body).

### 2. Live note gains updater fields; creation fields stay immutable

- **Choice:** Add nullable `updated_by` (FK User, `SET_NULL`) and nullable `updated_at` on `CustomerAdminNote`. Leave `created_by` / `created_at` untouched forever. Serializer exposes `updated_by` display name (same naming rules as `created_by`) and `updated_at`; null when never edited.
- **Rationale:** Meets “who/when last edited” without rewriting creation audit.
- **Alternatives:** Derive last edit only from latest revision row (extra join on every list); omit columns and force clients to call a revisions API (worse UX).

### 3. Append-only revision rows, not note duplication

- **Choice:** New model e.g. `CustomerAdminNoteRevision` with FK to note (`CASCADE`), `body` (previous value), `edited_by`, `edited_at`, optional `public_id`. On successful PATCH when trimmed body differs: in one `transaction.atomic()`, insert revision with old body, then set new `body` + `updated_by`/`updated_at`. No-op same-body PATCH may return `200` without a revision.
- **Rationale:** Spec requires prior content retention without changing note identity or list order.
- **Alternatives:** Soft-supersede + new note row (violates “must not duplicate” / “must not become latest”); store only last previous body on the note (loses multi-edit history).

### 4. Service-layer update

- **Choice:** `update_customer_admin_note(note, *, body, actor)` in `user_management/services/` validates non-empty trimmed body (max 4000), loads note scoped to customer, writes revision + update. View: permission, lookup, serializer, call service, return `CustomerAdminNoteSerializer`.
- **Rationale:** Matches project convention; keeps tests unit-friendly.
- **Alternatives:** Inline create-style logic in the view (inconsistent with growing workflow).

### 5. Permissions stay `IsVerifiedAdmin` for all note ops

- **Choice:** Any verified admin may edit any note on any customer they can access via the existing ViewSet object scope. No creator-only lock.
- **Rationale:** Matches product rule; same gate as list/create.
- **Alternatives:** Creator-only edit (rejected by requirements).

### 6. Frontend inline edit, not modal

- **Choice:** Pencil on latest + each history row; swap `NoteBody` for textarea; Save Changes / Cancel; `updateAdminCustomerNote` → React Query invalidate `['admin','customers', publicId, 'notes']`. Show “Edited by X · {updated_at}” when `updated_at` is present. Follow admin Pencil + outline Cancel + primary Save patterns.
- **Rationale:** Notes are short CRM text; inline matches Add note form already in the panel.
- **Alternatives:** Modal editor (heavier; fine later if body length UX suffers).

### 7. Cross-repo apply sequencing

- **Choice:** Ship backend migration + API + tests first; then frontend types/API/hooks/UI. Document contract in `user_management/docs/backend/` and `user_management/docs/frontend/`. Update/supersede frontend change `admin-customer-notes` append-only requirement during frontend tasks.
- **Rationale:** UI depends on PATCH + new response fields; OpenSpec planning home is backend but tasks already cross into `befood-frontend` elsewhere.

## Risks / Trade-offs

- [Existing clients assume append-only / no `updated_*`] → Additive response fields; PATCH is new. Document explicitly; keep GET/POST shapes stable aside from new nullable fields.
- [Revision table growth] → One row per successful content change; acceptable for CRM volume. Index `(note, -edited_at)`.
- [Same-body PATCH spam] → Skip revision when body unchanged after trim.
- [Frontend OpenSpec conflict] → Explicit task to revise sibling `admin-customer-notes` delta / docs so append-only PATCH rejection is removed.
- [List still page_size 20] → Unchanged; edit does not require full history load beyond current panel behavior.

## Migration Plan

1. Add `updated_by`, `updated_at` (null) to `CustomerAdminNote`; create `CustomerAdminNoteRevision` table.
2. Deploy backend; existing notes remain valid (`updated_*` null).
3. Enable PATCH action + OpenAPI; extend tests (replace “mutation rejected” expectations for PATCH only; DELETE still rejected).
4. Deploy frontend edit UI against the new contract.
5. Rollback: revert frontend first; backend fields/table are additive and safe to leave; disable PATCH route if needed.

## Open Questions

- None that block specs or tasks. Revision list API / Admin UI for past versions can be a follow-up if ops need it.
