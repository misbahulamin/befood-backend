# Proposal

## Why

BeFood still ships Privacy Policy as hardcoded website copy and shows Privacy/Terms as mobile placeholders, so legal content cannot be updated without a release. Admins already manage FAQ types and published Q&A through a CMS-style admin UI backed by `/faqs/`; Terms & Policy needs the same dynamic lifecycle so website and mobile stay in sync from one source of truth.

## What Changes

- Add a new Django app (proposed `policies`) modeled on `faqs`, with separate **Policy Type** and **Policy Item** entities (not shared FAQ tables).
- Verified admins can CRUD Policy Types (name, slug, description, sort order, active/inactive) and Policy Items (type, title, rich-text content, sort order, published/draft) via admin REST APIs.
- Expose a public, unauthenticated nested catalog API that returns only **active** types that have at least one **published** item; drafts and inactive types never appear.
- Sanitize rich-text HTML on write (and document allowlisted tags/attributes) so published content is safe to render on web and mobile.
- Seed initial Policy Types/Items from the current hardcoded website Privacy Policy (and any existing Terms content if present) so legal copy is not lost.
- **Sibling repos (tracked here; implemented outside this OpenSpec root):**
  - Frontend admin: System nav item **Terms & Policy** at `/admin/terms-policies`, mirroring `/admin/faqs` layout and reusing `RichTextEditor`.
  - Public website: unified `/terms-policies` page fed by the public API; footer link; redirects from `/privacy-policy` (and any legacy terms URL) into the matching policy section.
  - Mobile: replace separate Privacy/Terms profile placeholders with one **Terms & Policy — শর্তাবলি ও নীতিমালা** screen mirroring FAQ catalog UX (loading/empty/error/retry, accordion for long content).
- Existing FAQ APIs, admin UI, and mobile FAQ screens MUST remain unchanged.

## Capabilities

### New Capabilities

- `policy-type-management`: Verified-admin REST CRUD for Policy Types (name, slug, description, sort order, active lifecycle) that group policy items.
- `policy-item-management`: Verified-admin REST CRUD for Policy Items (title, rich-text content, type association, publish state, sort order, audit timestamps/actors); items MUST reference an existing type; content MUST be sanitized.
- `public-policy-feed`: Unauthenticated public API returning active Policy Types with nested published items only, ordered for website and mobile display; supports stable slug-based deep links for legacy redirects.

### Modified Capabilities

- (none) — FAQ capabilities stay as-is; Terms & Policy is a parallel catalog.

## Impact

- **Backend (this repo):** new `policies` app (`models`, migrations, serializers, services, filters, viewsets, URLs under e.g. `/policies/`), `IsVerifiedAdmin` for admin routes, `AllowAny` for public catalog, tests, OpenAPI, `policies/docs/backend/` + `policies/docs/frontend/`, optional data migration/seed from existing Privacy Policy HTML/text.
- **Frontend (`befood-frontend`):** admin page + API client/hooks mirroring FAQ admin; public Terms & Policy page; footer + redirects; reuse `@/components/rich-text`.
- **Mobile (`befood_mobile`):** new feature module mirroring `lib/faqs/` (service, cubit, page, accordion); profile menu consolidation.
- **Dependencies:** reuse FAQ patterns (`PublicIdMixin`, admin pagination, nested public catalog); add HTML sanitization library if not already present for server-side writes.
- **Out of scope:** merging FAQ and Policy into one generic CMS; bilingual field pairs; scheduled publish windows; versioning/history UI beyond `created_by` / `updated_by` / `published_at`; changing FAQ contracts.
