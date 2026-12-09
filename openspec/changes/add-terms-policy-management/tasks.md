# Tasks

## 1. Backend app scaffold

- [x] 1.1 Create Django app `policies` with standard layout (`models`, `admin`, `filters`, `api/`, `services/`, `tests/`, `docs/`) and register it in `INSTALLED_APPS`; verify Django starts without import errors
- [x] 1.2 Mount `policies.api.urls` at `/policies/` in `core/urls.py` and verify the route prefix appears in URL reverse / OpenAPI generation

## 2. Models, sanitization, and catalog services

- [x] 2.1 Implement `PolicyType` and `PolicyItem` models with `PublicIdMixin`, fields from design (including `slug`, `description`, publish/audit fields), indexes, and `PROTECT` FK; verify migrations apply cleanly
- [x] 2.2 Implement `sanitize_policy_content` (allowlist aligned with TipTap features) and wire it into item create/update validation; verify unit tests reject blank/unsafe HTML and preserve allowlisted markup
- [x] 2.3 Implement `get_public_policy_catalog` and `delete_policy_type` services mirroring FAQ visibility/delete rules; verify service-level tests for active+published filtering and delete-with-children failure

## 3. Admin and public APIs

- [x] 3.1 Implement admin Policy Type ViewSet/serializers/filters under `/policies/types/` with `IsVerifiedAdmin`, `public_id` lookup, search/active filters, and 409/422 on non-empty delete; verify API tests cover CRUD, duplicate name/slug, and permission denials
- [x] 3.2 Implement admin Policy Item ViewSet/serializers/filters under `/policies/items/` with type association, publish defaults, `published_at` / created_by / updated_by behavior, and search/status filters; verify API tests cover CRUD, publish/unpublish, and filters
- [x] 3.3 Implement `GET /policies/public/` nested catalog (`AllowAny`) returning only active types with published `items` and `slug`; verify visibility matrix tests (draft/inactive omitted, ordering stable, no integer `id`)
- [x] 3.4 Add OpenAPI schema tags/examples for the three surfaces and write `policies/docs/backend/policy-system.md` plus `policies/docs/frontend/policy-admin.md` and `policy-public.md`; verify docs match live serializer fields and example paths

## 4. Content seed / preservation

- [x] 4.1 Add data migration or management command seeding Policy Type `privacy-policy` (and items) from current website Privacy Policy copy, plus Terms shell type `terms-and-conditions` (unpublished stub per design); verify seed is idempotent and public catalog shows Privacy after publish flags are set as intended

## 5. Frontend admin (sibling repo `befood-frontend`)

- [x] 5.1 Add System sidebar **Terms & Policy** under FAQs, route `/admin/terms-policies`, and page chrome title; verify nav navigates to the new page
- [x] 5.2 Port FAQ admin API/hooks/types/schemas/forms/modals/page patterns to Policy Types and Items, reusing `RichTextEditor`; verify create/edit/delete/publish/search/filter and delete confirmation work against `/policies/` APIs
- [x] 5.3 Invalidate/refetch public policy queries on admin mutations (same pattern as FAQ); verify admin publish appears on public catalog after refresh

## 6. Public website (sibling repo `befood-frontend`)

- [x] 6.1 Build `/terms-policies` public page consuming `GET /policies/public/` with category navigation, rich-text rendering via `RichTextContent`, responsive layout, and loading/empty/error states; verify against seeded catalog
- [x] 6.2 Add footer Terms & Policy link; redirect `/privacy-policy` to `/terms-policies#privacy-policy` (slug anchor); verify legacy URL lands on Privacy section without losing content
- [x] 6.3 Confirm hardcoded `PrivacyPolicyPage` body is no longer the source of truth (redirect-only or removed after catalog parity); verify no broken internal links

## 7. Mobile app (sibling repo `befood_mobile`)

- [x] 7.1 Add Terms & Policy feature mirroring `lib/faqs/` (implemented as `lib/terms_policy/` with API keys, DTO, service, cubit/state, page, DI, route); verify unit/widget tests for catalog parse and error mapping
- [x] 7.2 Replace Profile Privacy + Terms placeholders with one **Terms & Policy — শর্তাবলি ও নীতিমালা** entry opening the new screen; verify loading/empty/error/retry/back and expandable long content
- [x] 7.3 Confirm FAQ profile entry and FAQ screen remain unchanged; verify regression on `/faq`

## 8. Cross-platform integration checks

- [x] 8.1 Run backend policy test suite and confirm existing FAQ tests still pass
- [x] 8.2 End-to-end smoke: admin creates type+item → publish → website and mobile show content; unpublish/inactive → public clients hide it; sort_order matches across platforms

## Workflow follow-up

- After backend + sibling clients are verified, archive this OpenSpec change.
- Coordinate frontend/mobile PRs with the backend deploy that exposes `/policies/`.
