# Proposal

## Why

BeFood needs a production-grade Central MCP Server so authorized AI assistants (ChatGPT, Claude) can securely analyze business data and execute approved operational/marketing actions via natural language. Phase 01 is audit-and-discovery only: the existing Django backend already has a rich service layer, but MCP must reuse those authoritative services rather than reimplement business rules, and must not ship until architecture, security, tool inventory, and risk boundaries are evidence-based.

## What Changes

- Document a complete Phase 01 backend audit (`docs/mcp/PHASE_01_AUDIT.md`) covering architecture, modules, business rules, analytics readiness, marketing infrastructure, MCP tool catalogs, security, feasibility, and phased roadmap.
- Introduce MCP planning capabilities that define future secure remote MCP behavior: authentication/scopes, read-only analytics/ops tools, controlled action tools with backend-enforced confirmation, and a same-repo ASGI runtime strategy that reuses Django services.
- **No production code, schema, migration, endpoint, or package changes in this change.** Implementation begins only after review via a later apply/phase workflow.

## Capabilities

### New Capabilities
- `mcp-server-security`: OAuth-compatible remote MCP auth, identity mapping to BeFood staff, role/scope model, redaction, audit, rate limits, prompt-injection defenses, and backend-enforced action confirmation (AI tool call alone never equals approval).
- `mcp-read-tools`: Catalog and contracts for secure read-only MCP tools over dashboard, customers, subscriptions, meals/orders, packages/menus, wallet summaries, delivery, finance/expenses, support, and marketing analytics — reusing existing Django services.
- `mcp-controlled-actions`: Catalog and contracts for low/medium-risk write tools (profile updates, meal-off, support status, campaign draft/schedule) with preview/confirm/idempotency; explicitly prohibit unrestricted wallet adjustments and money transfers.
- `mcp-runtime-integration`: Same-repository MCP ASGI entrypoint strategy, Django ORM sync/async boundaries, deployment isolation from Gunicorn customer APIs, and reuse of existing services without a new Django project.

### Modified Capabilities
- (none — Phase 01 is discovery/planning; existing domain specs remain the source of truth for business behavior)

## Impact

- **Docs:** `docs/mcp/PHASE_01_AUDIT.md` (allowed documentation artifact).
- **Planning only:** `openspec/changes/befood-ai-mcp-phase-01-audit/` artifacts.
- **Future code (not this change):** new `mcp/` (or equivalent) Django app, MCP Python SDK dependency, separate ASGI process, OAuth resource-server wiring, tool wrappers around existing `*/services/` modules.
- **Reuse targets:** `user_management`, `orders`, `wallet`, `admin_wallet`, `meals`, `delivery_zones`, `notifications`, `support`, `referrals`, `inventory`, `search`, `permissions`.
- **Non-impact this phase:** no API contract breaks, no DB changes, no env changes, no Celery introduction, no payment-gateway work.
