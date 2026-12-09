# Design

## Context

See proposal.md for motivation. Observed FAQ pattern to mirror:

- Django app `faqs` with `FaqType` / `FaqQuestion`, `PublicIdMixin`, admin ViewSets (`IsVerifiedAdmin`), public nested list at `GET /faqs/public/`, hard-delete types blocked while children exist (`PROTECT` + service guard → 409).
- Frontend admin at `/admin/faqs` (System sidebar), split pane types/items, TipTap via `@/components/rich-text` (`RichTextEditor` / `RichTextContent` + client `sanitizeRichTextHtml`).
- Public website currently hardcodes Privacy Policy at `/privacy-policy` (`PrivacyPolicyPage.tsx`); footer links only Privacy. No Terms route found.
- Mobile Profile has FAQ (`/faq` via `lib/faqs/`) plus Privacy/Terms **placeholders** (“শীঘ্রই”) — no API yet.
- FAQ backend does **not** server-sanitize HTML today; this change adds server-side sanitization for Policy content (stricter than FAQ status quo).
- OpenSpec root and apply edits for this change live in `befood-backend`; frontend/mobile work is sibling-repo follow-through tracked in tasks.

## Goals / Non-Goals

**Goals:**

- Parallel CMS catalog for Terms & Policy with the same operational shape as FAQ (admin CRUD + public nested feed).
- Safe rich-text storage/render path aligned with existing TipTap allowlist.
- Preserve existing Privacy Policy copy via seed/data migration; support legacy URL redirects via type `slug`.
- Keep FAQ and Policy data/APIs fully separate.

**Non-Goals:**

- Generic multi-content CMS unifying FAQ + Policy + Blog.
- Changing FAQ models, endpoints, or UI.
- Scheduled publish windows / content versioning UI.

**Cross-repo apply (authorized):** Tasks 5.x–7.x and 8.2 are implemented in sibling repos `befood-frontend` and `befood_mobile` under this same OpenSpec change (no duplicate change). Backend tasks already shipped are not re-implemented.

## Decisions

### 1. New app `policies` (not reuse `faqs`)

- **Choice:** Dedicated `policies` app mounted at `/policies/` in `core/urls.py`.
- **Why:** Proposal requires separate data/business logic; avoids breaking FAQ and keeps permissions/docs clear.
- **Alternatives:** Extend `faqs` with a `kind` discriminator — rejected (couples unrelated products, riskier migrations).

### 2. Models mirror FAQ + requested extras

**PolicyType:** `PublicIdMixin`, `name` (unique), `slug` (unique, URL-safe), `description` (blank OK), `sort_order`, `is_active`, timestamps. Meta ordering `sort_order, created_at, id`.

**PolicyItem:** `PublicIdMixin`, FK `type` → `PolicyType` (`PROTECT`, `related_name='items'`), `title`, `content` (TextField HTML), `is_published`, `sort_order`, `created_by` / `updated_by` (nullable FK to user), `published_at` (nullable), timestamps.

- **Slug:** Auto-suggest from `name` on create if omitted; admin may override; uniqueness enforced. Used for `#privacy-policy`-style anchors and redirects.
- **published_at:** Set when transitioning draft → published; retain last value on unpublish (simpler audit; public feed uses `is_published` only).
- **Alternatives:** Single long-form document per type — rejected; product wants FAQ-like multi-item sections under each policy.

### 3. API surface parallel to FAQ

| Audience | Paths |
|----------|--------|
| Public | `GET /policies/public/` — nested types + `items`, no pagination |
| Admin types | `/policies/types/` CRUD, lookup `public_id` |
| Admin items | `/policies/items/` CRUD, filters `type_public_id`, `is_published`, `search` |

- Nested public field name: `items` (not `questions`) to match domain language.
- Admin serializers expose `type_public_id`; never integer `id`.
- Permissions: admin `IsVerifiedAdmin`; public `AllowAny` + empty `authentication_classes` (same as FAQ).

### 4. Services

- `get_public_policy_catalog()` — active types with `published_count > 0`, prefetch published items ordered by `sort_order`.
- `delete_policy_type()` — 409/422 if items exist.
- `sanitize_policy_content(html)` — server allowlist aligned with TipTap features (p, strong/b, em/i, u, h2, h3, ul/ol/li, blockquote, a[href], alignment classes/attrs as used by editor). Strip scripts/handlers.
- Prefer sharing allowlist constants with any future FAQ hardening, but do not change FAQ write path in this change.

### 5. Seed / content preservation

- Data migration or management command seeds:
  - Type `প্রাইভেসি পলিসি` / slug `privacy-policy` with one or more items converted from `PrivacyPolicyPage` sections.
  - Type `টার্মস ও কন্ডিশনস` / slug `terms-and-conditions` (empty or minimal placeholder item unpublished until legal copy ready) so mobile/web nav has a stable target.
- Additional example types (refund, delivery, etc.) are **not** required at launch; admins create them dynamically.

### 6. Client architecture (sibling repos)

**Frontend admin:** Clone FAQ admin feature modules (`AdminFaqsPage`, forms/modals, hooks, API) → Terms & Policy equivalents; sidebar under System below FAQs; route `/admin/terms-policies`; reuse `RichTextEditor`.

**Frontend public:** New page `/terms-policies` fetching `GET /policies/public/`; category nav by type; render `content` via `RichTextContent`; footer link; `Navigate`/`redirect` from `/privacy-policy` → `/terms-policies#privacy-policy` (or equivalent slug query).

**Mobile:** Feature lives at `lib/terms_policy/` (FAQ-shaped: DTO/service/cubit/page); Settings Legal entry pushes `/profile/terms-policy`; Bangla label `শর্তাবলি ও নীতিমালা`; consumes `GET /policies/public/`.

### 7. Docs & tests

- Backend docs: `policies/docs/backend/policy-system.md`.
- Frontend docs: `policies/docs/frontend/policy-admin.md`, `policy-public.md` (mobile notes in public or separate short section).
- Tests: mirror `faqs/tests/test_faqs.py` — admin CRUD, permission denials, public visibility matrix, sanitization cases, delete-with-children conflict.

## Risks / Trade-offs

- **[Risk] Sibling-repo drift** → Mitigation: ship backend contract docs first; keep response shapes FAQ-familiar; checklist tasks for frontend/mobile.
- **[Risk] Seed HTML diverges from current Privacy page styling** → Mitigation: convert section structure to TipTap-friendly HTML; QA against live page before publish.
- **[Risk] Sanitizer strips alignment TipTap needs** → Mitigation: lock allowlist against `RichTextEditor` output in a golden-fixture test.
- **[Trade-off] Stricter sanitization than FAQ** → Acceptable; Policy is legal content; FAQ hardening deferred.
- **[Trade-off] Unpublish retains `published_at`** → Prefer audit clarity over “never published” null; public clients ignore the field.

## Migration Plan

1. Ship `policies` models + migrations; register URLs; deploy backend.
2. Run seed/data migration for Privacy (and Terms shell type).
3. Deploy frontend admin + public page + redirects; update footer.
4. Release mobile with unified Terms & Policy screen.
5. After public page verified, keep `/privacy-policy` as redirect-only (do not delete route abruptly).
6. Rollback: disable public clients’ new routes / hide nav; admin APIs unused is safe; drop app only if never shipped to prod with critical data (prefer feature-flag via empty catalog / inactive types).

## Open Questions

- Exact Bangla display labels for seeded non-Privacy types beyond Privacy + Terms shell — defer to admin content entry.
- Whether Terms seed should include a published stub vs unpublished draft — default: unpublished until legal review.
