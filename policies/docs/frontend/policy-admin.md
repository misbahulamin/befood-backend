# Frontend — Terms & Policy Admin

Backend overview: [`../backend/policy-system.md`](../backend/policy-system.md).

Public website / mobile feed: [`policy-public.md`](policy-public.md).

## What to build (sibling repo `befood-frontend`)

Admin UI (mirror `/admin/faqs`) to:

1. Create / edit / deactivate Policy **Types** (name, slug, description, sort order).
2. Create / edit / publish Policy **Items** under a type (rich text via `RichTextEditor`).
3. Never show drafts on public clients until `is_published=true`.

Suggested route: `/admin/terms-policies` under System sidebar **Terms & Policy** (below FAQs).

Target client: **web admin**.

## Auth

```http
Authorization: Token <admin_token>
```

Caller must be a **verified admin**. Customers and unverified admins receive `403`.

## Recommended workflow

1. `POST /policies/types/` — create section (`name`, optional `slug` / `sort_order` / `description`).
2. `POST /policies/items/` — add item with `type_public_id` (starts unpublished).
3. `PATCH /policies/items/{public_id}/` with `{ "is_published": true }` when ready.
4. Confirm on `GET /policies/public/` (no auth) that the item appears.
5. Invalidate/refetch any cached public policy queries after mutations (same pattern as FAQ).

## Endpoint grid

| UI action | Method | Path |
|-----------|--------|------|
| List types | GET | `/policies/types/` |
| Create type | POST | `/policies/types/` |
| Update type | PATCH | `/policies/types/{public_id}/` |
| Delete type | DELETE | `/policies/types/{public_id}/` |
| List items | GET | `/policies/items/?type_public_id=&is_published=` |
| Create item | POST | `/policies/items/` |
| Publish / edit | PATCH | `/policies/items/{public_id}/` |
| Delete item | DELETE | `/policies/items/{public_id}/` |

Admin lists are paginated (default `page_size=50`, max `200`).

## Create type example

```http
POST /policies/types/
Authorization: Token <token>
Content-Type: application/json

{
  "name": "Refund Policy",
  "slug": "refund-policy",
  "description": "How refunds work",
  "sort_order": 2,
  "is_active": true
}
```

```json
{
  "public_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
  "name": "Refund Policy",
  "slug": "refund-policy",
  "description": "How refunds work",
  "sort_order": 2,
  "is_active": true,
  "item_count": 0,
  "created_at": "2026-12-08T00:00:00Z",
  "updated_at": "2026-12-08T00:00:00Z"
}
```

Omit `slug` to auto-generate from `name` (e.g. `Delivery Policy` → `delivery-policy`).

## Create / publish item example

```http
POST /policies/items/
Authorization: Token <token>
Content-Type: application/json

{
  "type_public_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
  "title": "Overview",
  "content": "<p>Refunds are processed within 7 days.</p>",
  "sort_order": 0
}
```

Defaults: `is_published=false`, `published_at=null`.

```http
PATCH /policies/items/{public_id}/
Authorization: Token <token>
Content-Type: application/json

{ "is_published": true }
```

First publish sets `published_at`. Unpublish keeps the historical timestamp.

## Important field notes

| Field | Meaning |
|-------|---------|
| `public_id` | Stable UUID used in all paths; never use integer `id` |
| `type_public_id` | Parent type UUID (write + read on admin item responses) |
| `content` | HTML; server strips unsafe tags; blank HTML is rejected |
| `item_count` | Admin type list helper (number of items, including drafts) |
| `created_by` / `updated_by` | Display labels for the admin who wrote the item |

## Errors to handle in UI

| Status | When |
|--------|------|
| 400 | Validation (duplicate name/slug, blank content, unknown type) |
| 401 / 403 | Missing or insufficient auth |
| 404 | Unknown `public_id` (integer PK paths also 404) |
| 409 | Delete type while items still exist |

## Filters

- Types: `?is_active=true|false`, `?search=`, `?ordering=sort_order`
- Items: `?type_public_id=`, `?is_published=`, `?search=`, `?ordering=sort_order`
