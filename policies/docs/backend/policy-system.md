# Backend — Terms & Policy System

## Quick summary

Verified admins manage Policy **Types** (sections such as Privacy / Terms) and Policy **Items** (titled rich-text blocks under a type). Website and mobile clients load one nested catalog of active types with published items only.

| Audience | Method | Path | Auth |
|----------|--------|------|------|
| Public catalog | `GET` | `/policies/public/` | None |
| Admin types | `GET\|POST` | `/policies/types/` | Token + verified admin |
| Admin type detail | `GET\|PATCH\|DELETE` | `/policies/types/{public_id}/` | Token + verified admin |
| Admin items | `GET\|POST` | `/policies/items/` | Token + verified admin |
| Admin item detail | `GET\|PATCH\|DELETE` | `/policies/items/{public_id}/` | Token + verified admin |

## Permissions

| Actor | Admin CRUD | Public feed |
|-------|------------|-------------|
| Anonymous | 401 | Allowed |
| Customer / non-admin | 403 | Allowed |
| Unverified admin | 403 | Allowed |
| Verified admin (`IsVerifiedAdmin`) | Allowed | Allowed |

## Models

### `PolicyType`

| Field | Notes |
|-------|--------|
| `public_id` | UUID, API identity |
| `name` | Required, unique (case-insensitive at API layer) |
| `slug` | Required, unique, URL-safe; auto-suggested from `name` if omitted |
| `description` | Optional plain text |
| `sort_order` | Lower first (default `0`) |
| `is_active` | Inactive types never appear on public feed (default `true`) |

### `PolicyItem`

| Field | Notes |
|-------|--------|
| `public_id` | UUID, API identity |
| `type` | FK → `PolicyType`, `on_delete=PROTECT` |
| `title` | Required non-blank |
| `content` | Required rich-text HTML; sanitized on write |
| `is_published` | Default `false` (draft) |
| `sort_order` | Lower first within type (default `0`) |
| `published_at` | Set on first publish; retained on unpublish |
| `created_by` / `updated_by` | Nullable FK to user; shown as display labels in admin API |

## Publish rules (public feed)

A type appears on `GET /policies/public/` only when:

1. `is_active=true`
2. It has **at least one** item with `is_published=true`

Nested `items` include **only** published rows. Drafts never leak. Admin-only fields (`is_published`, `created_by`, …) are omitted from the public payload.

## Content sanitization

On create/update, `content` is sanitized with a TipTap-aligned allowlist (`p`, headings, bold/italic/underline, lists, blockquote, links, alignment classes/styles). Scripts, event handlers, and unsafe URLs are stripped. Blank HTML (no visible text) is rejected with a validation error.

## Delete guard

`DELETE /policies/types/{public_id}/` returns **409 Conflict** when the type still has items. Delete or move items first. Empty types may be deleted (`204`).

## Ordering

Types and nested items: `sort_order` ascending, then `created_at`, then `id`.

## Seed / content preservation

```bash
python manage.py seed_policies
```

Idempotent seed creates:

| Type name | Slug | Items |
|-----------|------|--------|
| প্রাইভেসি পলিসি | `privacy-policy` | Published sections from the previous hardcoded website Privacy Policy |
| টার্মস ও কন্ডিশনস | `terms-and-conditions` | Unpublished stub until legal copy is ready |

A data migration also runs the same seed once on migrate.

## How to verify

```bash
python manage.py test policies.tests.test_policies
python manage.py test faqs.tests.test_faqs
```

Swagger: `/api/docs/` — tags **Public Policies**, **Admin Policy Types**, **Admin Policy Items**.
