# Admin customer notes (CRM)

## Quick summary

Verified admins can list, append, and **edit in place** CRM notes on a customer profile. Notes stay ordered by **creation time** (newest first). Editing updates the same row, stamps last updater metadata, and stores the previous body in a revision table. There is **no delete**.

| Method | Path | Why |
|--------|------|-----|
| `GET` | `/api/v1/web/customers/{customer_public_id}/notes/` | List notes for one customer (paginated, newest-first by `created_at`) |
| `POST` | `/api/v1/web/customers/{customer_public_id}/notes/` | Append a new note (does not overwrite prior notes) |
| `PATCH` | `/api/v1/web/customers/{customer_public_id}/notes/{note_public_id}/` | Update one note’s body in place |

Base path: `/api/v1/web/customers/`  
Auth header: `Authorization: Token <admin_token>`  
Client: Admin web only (`X-Client-Type: web` optional; same as other admin customer routes)

## Permissions

| Actor | List | Create | PATCH | DELETE |
|-------|------|--------|-------|--------|
| Verified admin (`IsVerifiedAdmin`) | Yes | Yes | Yes (any note on that customer) | No |
| Customer / other roles | `401`/`403` | `401`/`403` | `401`/`403` | N/A |
| Unauthenticated | `401` | `401` | `401` | N/A |

Any verified admin may edit another admin’s note. Original `created_by` / `created_at` never change.

## Key models

### `CustomerAdminNote`

| Field | Meaning |
|-------|---------|
| `public_id` | Opaque UUID used in API paths and payloads |
| `customer` | FK to `CustomerProfile` |
| `body` | Current note text (max 4000 after trim) |
| `created_by` | Admin who created the note (`SET_NULL` if user removed) |
| `created_at` | Creation time — **immutable**; drives list order / “latest” |
| `updated_by` | Last editor (`null` if never edited) |
| `updated_at` | Last successful content edit (`null` if never edited) |

### `CustomerAdminNoteRevision`

| Field | Meaning |
|-------|---------|
| `note` | FK to live note (`CASCADE`) |
| `body` | Previous body before that edit |
| `edited_by` | Admin who performed the edit |
| `edited_at` | When the revision was written |

Revisions are **storage/audit only** in v1 — list/detail responses do **not** include a revision array.

## Business rules

1. Body must be non-empty after trim; max length **4000**.
2. `POST` always inserts a **new** note row.
3. `PATCH` updates the existing note’s `body` only (plus updater stamps when content changes).
4. Successful content change writes one revision with the **previous** body, then updates the live note inside `transaction.atomic()`.
5. Same trimmed body as current → `200` with no revision and no change to `updated_*`.
6. Editing an older note must **not** bump `created_at` and must **not** make it the “latest” note.
7. `DELETE` / `PUT` are unsupported (`404` or `405`).
8. Note must belong to the customer in the path; wrong customer or unknown ids → `404`.

## Workflow

### A. Read notes on a profile

1. Resolve customer via normal Admin Customer Detail (`GET /api/v1/web/customers/{public_id}/`).
2. Call `GET .../notes/?page=1&page_size=20`.
3. Treat `results[0]` as **latest** (newest `created_at`). Remaining rows are history.
4. Never-edited notes return `"updated_by": null`, `"updated_at": null`.

### B. Append a note

1. `POST .../notes/` with `{ "body": "..." }`.
2. Expect `201` and the new note payload.
3. Re-list: new note is first; prior notes unchanged.

### C. Edit a note (latest or history)

1. `PATCH .../notes/{note_public_id}/` with `{ "body": "..." }`.
2. Expect `200` with updated `body`, same `created_by` / `created_at`, and populated `updated_by` / `updated_at` when content changed.
3. Re-list: **order by creation unchanged** — editing history does not promote that note to latest.
4. DB: one new `CustomerAdminNoteRevision` row with the previous body (when content changed).

## Request / response examples

### List (`GET`)

```http
GET /api/v1/web/customers/11111111-1111-1111-1111-111111111111/notes/?page=1&page_size=20
Authorization: Token <admin_token>
```

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "public_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "body": "Will recharge tomorrow",
      "created_by": "Ops Admin",
      "created_at": "2026-12-07T10:00:00Z",
      "updated_by": null,
      "updated_at": null
    },
    {
      "public_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      "body": "Called about pause — clarified Friday",
      "created_by": "Ops Admin",
      "created_at": "2026-12-06T12:00:00Z",
      "updated_by": "Other Admin",
      "updated_at": "2026-12-07T09:30:00Z"
    }
  ]
}
```

### Create (`POST`)

```json
{ "body": "  First note  " }
```

`201` response (trimmed body; updater fields null):

```json
{
  "public_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "body": "First note",
  "created_by": "Ops Admin",
  "created_at": "2026-12-06T12:00:00Z",
  "updated_by": null,
  "updated_at": null
}
```

### Update (`PATCH`)

```http
PATCH /api/v1/web/customers/11111111-1111-1111-1111-111111111111/notes/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/
Authorization: Token <admin_token>
Content-Type: application/json

{ "body": "Called about pause — clarified Friday" }
```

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

Display name rules for `created_by` / `updated_by`: `"First Last"` if present, else email, else `"Former admin"` when the user FK is null. `updated_by` is `null` when the note was never edited.

## Errors

| Status | When |
|--------|------|
| `400` | Blank/whitespace body or body longer than 4000 |
| `401` | Missing/invalid token |
| `403` | Authenticated but not verified admin |
| `404` | Unknown customer (ViewSet object 404) **or** unknown / wrong-customer note (`detail`: `Note not found.`) |
| `404` / `405` | `DELETE` or `PUT` on a note |

### Distinct `404` bodies on `PATCH`

Clients must distinguish customer miss from note miss. Do **not** treat every notes `404` as a missing customer.

**Unknown customer** (customer public id does not exist) — ViewSet object lookup (`detail` is *not* `Note not found.`; typically DRF object 404 text such as `No CustomerProfile matches the given query.`):

```json
{ "detail": "No CustomerProfile matches the given query." }
```

**Unknown note or note not owned by that customer** (customer exists):

```json
{ "detail": "Note not found." }
```

Example — known customer, missing note id:

```http
PATCH /api/v1/web/customers/11111111-1111-1111-1111-111111111111/notes/99999999-9999-9999-9999-999999999999/
Authorization: Token <admin_token>
Content-Type: application/json

{ "body": "Does not matter" }
```

```json
{ "detail": "Note not found." }
```

If list/create for the same customer succeed but `PATCH` still returns `404`, check that the process has the `note_detail` route registered (`web_customers:admin-customer-note-detail`) and that the note `public_id` belongs to that customer.

## How to verify

```bash
python manage.py test user_management.tests.test_admin_customer_notes
```

Manual checklist:

1. Create two notes → list order newest-first.
2. PATCH latest → body + `updated_*` change; still first in list; revision exists.
3. PATCH older note → stays second; latest unchanged.
4. Blank PATCH → `400`, no revision.
5. Customer token → `403`; wrong customer path → `404`.

## OpenSpec

- Changes: `openspec/changes/add-customer-notes-edit/`, `openspec/changes/fix-customer-notes-edit-patch-404/`
- Delta capability: `admin-customer-notes`
