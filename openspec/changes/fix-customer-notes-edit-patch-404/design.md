# Design

## Context

See `proposal.md` for motivation. Prior change `add-customer-notes-edit` already added `CustomerAdminNote` updater fields, `CustomerAdminNoteRevision`, `update_customer_admin_note`, and `AdminCustomerViewSet.note_detail` at `PATCH .../customers/{public_id}/notes/{note_public_id}/`. Local URL reverse and `user_management.tests.test_admin_customer_notes` currently pass for happy-path PATCH.

Observed failure mode in Admin Panel: Save Changes surfaces `This customer could not be found.` for any notes `404`. Frontend `getCustomerErrorMessage` maps **all** `404` statuses to that string; `AdminCustomerNotesPanel.mapMutationError` uses it for update failures. Backend note miss currently returns generic `{'detail': 'Not found.'}`, so clients cannot distinguish customer vs note. A real note-miss, wrong-customer scope miss, or undeployed route therefore all look like a missing customer even when GET customer + GET/POST notes succeed.

## Goals / Non-Goals

**Goals:**

- Make PATCH not-found semantics machine- and human-distinguishable (customer vs note).
- Fix Admin notes error mapping and defensive customer-switch state so operators see the correct message and send the correct ids.
- Re-verify route registration, customer-scoped lookup, in-place update + revision behavior, and document the contract.
- Prove PATCH `200` + DB update with automated tests (and a short manual checklist).

**Non-Goals:**

- Redesigning the Notes UI or adding note delete / revision browser UI.
- Changing list/create payloads beyond clearer `404` wording where already shared.
- Re-opening or rewriting the completed `add-customer-notes-edit` change artifacts.

## Decisions

### 1. Stable `404` detail (or code) for note vs customer

- **Choice:** On `note_detail`, after a successful customer `get_object()`, return `404` with an explicit note-not-found detail (e.g. `Note not found.`) when the note public id is missing or not owned by that customer. Keep customer miss as the ViewSet’s normal object `404` (customer not found). Prefer stable `detail` strings the frontend can match; optional documented `code` only if the project already uses one for similar nested resources.
- **Rationale:** Spec requires distinct client-facing meaning; string match on `detail` matches existing admin error helpers without a large problem+json migration.
- **Alternatives:** Always `Not found.` (status quo — rejected); RFC 9457 `type` URIs only (heavier than sibling nested actions).

### 2. Frontend notes-specific error mapper

- **Choice:** Stop routing notes mutation `404` through `getCustomerErrorMessage`. Add a small notes helper (or extend the panel mapper) that: `404` + note wording → “Note not found.” / Note Not Found; `404` + customer wording or empty body → “This customer could not be found.” / Customer Not Found; keep `400` via `getApiErrorMessage`; leave overview/list customer errors on `getCustomerErrorMessage`.
- **Rationale:** Fixes the confirmed UX bug without changing global customer list/detail copy.
- **Alternatives:** Change `getCustomerErrorMessage` globally (risk of breaking other panels that rely on blanket 404 → customer).

### 3. Remount / reset notes panel on customer change

- **Choice:** Pass `key={customerPublicId}` (or equivalent reset of `editingNoteId` when `customerPublicId` changes) on `AdminCustomerNotesPanel` so edit draft state cannot target a previous customer’s note id after navigation.
- **Rationale:** Spec requires active customer identity; cheap defense even if current hooks already close over the latest id.
- **Alternatives:** Rely only on hook args (already mostly correct; still leaves stale `editingNoteId` UI).

### 4. Keep service update semantics; verify don’t rewrite

- **Choice:** Leave `update_customer_admin_note` atomic revision + immutable `created_*` behavior as-is unless audit finds a real update bug. Focus implementation on view 404 clarity, FE mapping, tests, and docs.
- **Rationale:** Unit/API tests already cover in-place update; the user-visible failure is primarily error semantics + possible stale/runtime routing, not the write path.
- **Alternatives:** Full rewrite of notes CRUD (out of scope).

### 5. Runtime verification gate

- **Choice:** Apply phase must run notes API tests and at least one live or client-driven PATCH against a known note, confirming `200` and DB body/`updated_*` change, before marking the change complete.
- **Rationale:** User required proof that PATCH works in the real stack, not only green unit tests or message-only FE fixes.

## Risks / Trade-offs

- [Detail-string matching is brittle] → Keep strings short and documented in backend/frontend docs; prefer exact phrases already used in tests.
- [Running server without latest code still 404s] → Tasks include restart/deploy check and URL reverse smoke; docs call out that list/create succeeding while PATCH 404s often means stale process or missing route.
- [Global 404 helper unchanged] → Other features keep old mapping; notes path is explicitly special-cased.

## Migration Plan

1. Ship backend note-vs-customer `404` detail (additive wording; same status codes).
2. Ship frontend notes error mapper + panel remount/reset.
3. No DB migration expected unless audit discovers a missing migration apply on an environment (then run existing `0027_customer_admin_note_edit_revision` only).
4. Rollback: revert FE mapper first; backend detail strings remain backward compatible for clients that ignore `detail`.

## Open Questions

- None that block implementation; if live audit finds a separate routing/proxy bug (e.g. PATCH blocked upstream), fix that under the same change and record it in task notes.
