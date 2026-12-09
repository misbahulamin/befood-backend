# Admin customer notes — Frontend integration

## Summary

Customer Detail **Overview** shows an Admin Notes panel: latest note, expandable history, add note, and **inline edit** (Pencil) for latest and history rows. Editing must **not** promote a history note to latest and must **not** full-page reload.

Sibling API contract: [admin-customer-notes.md](../backend/admin-customer-notes.md).

## Auth

- Verified admin token on `adminApi`
- Surface `401` / `403` / `404` with the same customer-management error helpers used elsewhere

## Endpoints used by the panel

| Action | Method | Path |
|--------|--------|------|
| List | `GET` | `/api/v1/web/customers/{publicId}/notes/?page=1&page_size=20` |
| Add | `POST` | `/api/v1/web/customers/{publicId}/notes/` |
| Edit | `PATCH` | `/api/v1/web/customers/{publicId}/notes/{notePublicId}/` |

## Types

```ts
type AdminCustomerNote = {
  public_id: string;
  body: string;
  created_by: string | null;
  created_at: string;
  updated_by: string | null; // null if never edited
  updated_at: string | null; // null if never edited
};

type AdminCustomerNoteCreatePayload = { body: string };
type AdminCustomerNoteUpdatePayload = { body: string };
```

## Integration steps

1. Load notes with `useAdminCustomerNotes(publicId)` (React Query key prefix `['admin','customers', publicId, 'notes']`).
2. `results[0]` = latest; `results.slice(1)` = history (creation order).
3. Add note: `useCreateAdminCustomerNote` → invalidate notes queries on success.
4. Edit note: `useUpdateAdminCustomerNote` → `PATCH` → invalidate same notes queries (no router navigation).
5. Show meta:
   - Always: `Created by {created_by} · {created_at}`
   - When `updated_at` present: `Edited by {updated_by} · {updated_at}`
6. Inline edit UX:
   - Pencil on latest + each history row
   - Textarea (max 4000), **Save Changes** (primary) + **Cancel** (outline)
   - Cancel restores read-only previous body locally (no API call)
7. Copy: notes are appendable **and** editable; history retains creation order. Do not claim “append-only / never overwritten” for the live body.

## Request / response examples

### PATCH success

Request:

```json
{ "body": "Called about pause — clarified Friday" }
```

Response `200`:

```json
{
  "public_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "body": "Called about pause — clarified Friday",
  "created_by": "Ops Admin",
  "created_at": "2026-12-06T12:00:00Z",
  "updated_by": "Other Admin",
  "updated_at": "2026-12-07T09:30:00Z"
}
```

### Validation error `400`

```json
{ "body": ["This field may not be blank."] }
```

Keep prior loaded note content visible; toast/inline error via `getApiErrorMessage` / notes-specific mapper (do **not** route every notes `404` through `getCustomerErrorMessage`).

### Distinct `404` on `PATCH`

**Customer not found** (unknown customer public id; `detail` is anything other than note-not-found wording):

```json
{ "detail": "No CustomerProfile matches the given query." }
```

UI: Customer Not Found — e.g. `This customer could not be found.`

**Note not found** (known customer, unknown or cross-customer note id):

```json
{ "detail": "Note not found." }
```

UI: Note Not Found — e.g. `Note not found.` (must not claim the customer is missing).

Also remount/reset the notes panel when `customerPublicId` changes so edit draft state cannot target a previous customer’s note id.

## Edge cases

| Case | UI behavior |
|------|-------------|
| Empty list | Empty state + Add note form |
| Edit history note | Row updates in history; latest section unchanged |
| Same body save | Backend may return `200` without `updated_*`; treat as success |
| Cancel | Discard draft; no invalidate |
| Notes `404` note miss | Note Not Found toast/message |
| Notes `404` customer miss | Customer Not Found toast/message |
| Switch customer while editing | Clear edit draft; PATCH must use the active customer + note ids |
| Load/create/update fail | Inline + toast error; do not clear overview |

## Code locations (`befood-frontend`)

- `src/features/admin/components/AdminCustomerNotesPanel.tsx`
- `src/features/admin/api/adminCustomerApi.ts` (`list` / `create` / `updateAdminCustomerNote`)
- `src/features/admin/hooks/useAdminCustomers.ts`
- `src/features/admin/types/customerManagementTypes.ts`

## Target client

Admin web only.
