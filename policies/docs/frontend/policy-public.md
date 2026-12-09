# Frontend / Mobile — Public Terms & Policy Catalog

Backend overview: [`../backend/policy-system.md`](../backend/policy-system.md).

Admin management: [`policy-admin.md`](policy-admin.md).

## What to build

### Website (`befood-frontend`)

1. New page `/terms-policies` that loads the public catalog once.
2. Category navigation by Policy Type (`name` + `slug` anchors).
3. Render nested item `content` with `RichTextContent`.
4. Loading / empty / error states.
5. Footer link **Terms & Policy**.
6. Redirect `/privacy-policy` → `/terms-policies#privacy-policy` (slug anchor). After parity, keep `/privacy-policy` as redirect-only (hardcoded page body is no longer source of truth).

### Mobile (`befood_mobile`)

1. New `lib/policies/` feature mirroring `lib/faqs/` (DTO, service, cubit, page, accordion).
2. Profile: replace separate Privacy + Terms placeholders with one entry  
   **Terms & Policy — শর্তাবলি ও নীতিমালা**.
3. FAQ profile entry and `/faq` screen remain unchanged.

Target clients: **web public** and **mobile**.

## Auth

**None.** Do not send `Authorization`.

```http
GET /policies/public/
```

## Success response example

```json
[
  {
    "public_id": "11111111-1111-1111-1111-111111111111",
    "name": "প্রাইভেসি পলিসি",
    "slug": "privacy-policy",
    "sort_order": 0,
    "items": [
      {
        "public_id": "22222222-2222-2222-2222-222222222222",
        "title": "Introduction",
        "content": "<p>Befood operates the Befood mobile application and website.</p>",
        "sort_order": 0
      }
    ]
  }
]
```

Response is a **JSON array** (not paginated). Types with no published items are omitted. Unpublished items never appear. Integer database `id` is not exposed. Admin audit fields are not exposed.

Seeded Terms type (`terms-and-conditions`) stays **out** of this feed until its stub is published.

## Field meanings

| Field | Use |
|-------|-----|
| `public_id` | Stable identity for list keys |
| `name` | Section heading |
| `slug` | URL hash / deep link (`#privacy-policy`) and legacy redirect target |
| `sort_order` | Display order (ascending) for types and nested items |
| `title` | Item heading inside a type |
| `content` | Sanitized HTML — render with the shared rich-text viewer |

## Rendering guidance

- Treat `content` as HTML already sanitized server-side; still run client `sanitizeRichTextHtml` / equivalent before inject.
- Empty array → friendly empty state (“Policies coming soon”).
- Preserve `sort_order` across website and mobile so sections match.
- Deep link example: `/terms-policies#privacy-policy` scrolls to the type whose `slug` is `privacy-policy`.

## Empty / visibility matrix

| Type state | Published items | In public feed? |
|------------|-----------------|-----------------|
| Active | ≥1 | Yes (published items only) |
| Active | 0 (all drafts) | No |
| Inactive | any | No |

## How to verify

1. Run `python manage.py seed_policies` (or migrate) on backend.
2. `GET /policies/public/` returns Privacy with published sections; Terms stub absent.
3. Admin publishes Terms stub → appears after refresh.
4. Unpublish / deactivate → disappears from public clients.
