# Design

## Context

See `proposal.md` for motivation. Evidence from Phase 01 audit of `F:\befood\Software\befood-backend`:

- Django 5.2.x, DRF, Channels/Daphne present; production HTTP is Gunicorn WSGI (`core/wsgi.py`); ASGI exists at `core/asgi.py` for support WebSockets.
- Auth for APIs is `AuthSessionAuthentication` + DRF Token (`user_management/authentication.py`), not wired SimpleJWT despite package presence.
- Business logic is concentrated in `*/services/` and already reused by views + management commands — ideal MCP reuse surface.
- Celery is unused; background work is cron management commands + in-process threads (push dispatch).
- Payments gateway app is skeleton/unrouted; live money movement is manual wallet funding (`wallet/services/funding.py`).
- Official MCP guidance: remote servers are OAuth 2.1 resource servers with audience-bound bearer tokens; Python SDK exposes `streamable_http_app()` as a Starlette ASGI app with `TokenVerifier` + `AuthSettings`.

Full evidence inventory: `docs/mcp/PHASE_01_AUDIT.md`.

## Goals / Non-Goals

**Goals:**
- Choose a same-repo MCP architecture that reuses domain services without duplicating business rules.
- Define auth/scopes, tool layering, confirmation protocol, and deployment isolation for later phases.
- Ground tool catalogs in existing services with feasibility and risk labels.

**Non-Goals:**
- Implementing MCP, installing packages, migrations, or new HTTP business endpoints in this change.
- Building payment gateway automation or Celery.
- Replacing AuthSession customer auth.
- Exposing unrestricted SQL/analytics warehouses in v1.

## Decisions

### Decision 1: OPTION B — Separate MCP ASGI process in the same repository (recommended)

**Choice:** Add an MCP app/module in-repo that boots Django and serves Streamable HTTP via MCP Python SDK (`mcp.streamable_http_app`), as a **separate process** from Gunicorn customer APIs.

**Rationale:**
- Services are sync Django ORM functions; they need the Django app registry, not a new project.
- Production already separates concerns (Gunicorn for HTTP; Channels ASGI path exists but WSGI deploy is primary). Mounting MCP inside `core/asgi.py` next to support websockets couples AI traffic to support realtime and complicates auth middleware.
- Separate process gives failure isolation, independent scaling, and cleaner OAuth resource URL (`https://mcp…/mcp`).
- Still imports the same `orders.services.*`, `wallet.services.*`, etc.

**Alternatives considered:**
- **OPTION A — Django-integrated MCP in same process as customer ASGI:** lower ops surface, but mixes AI load with support WS and customer HTTP; harder blast-radius control; current prod Gunicorn does not serve ASGI MCP anyway.
- **New Django project:** rejected — no blocking architectural need; would duplicate settings/models and violate audit constraints.

### Decision 2: MCP as OAuth resource server; BeFood staff identity mapping

**Choice:** Follow MCP OAuth 2.1 + Protected Resource Metadata. MCP validates audience-bound access tokens via SDK `TokenVerifier`. Map `sub`/claims → BeFood staff `User` with `AdminProfile` / group roles. Never accept customer AuthSession or Django admin passwords as MCP bearer tokens.

**Rationale:** Matches official MCP authorization and Python SDK patterns; preserves least privilege; avoids token passthrough confused-deputy failures.

**Alternatives:** Mint long-lived static MCP API keys only — acceptable for early internal lab, insufficient for ChatGPT/Claude remote production connectors.

### Decision 3: Thin MCP tool adapters over existing services

**Choice:** Tools validate inputs, enforce scopes/redaction/pagination, then call existing services such as:
- `user_management.services.admin_dashboard.build_dashboard_summary`
- `user_management.services.churn.build_churn_analytics`
- `orders.services.subscription_service.cancel_subscription` / `build_cancel_classification_payload`
- `orders.services.meal_off.customer_meal_off`
- `wallet.services.withdrawable.compute_maximum_withdrawable`
- `admin_wallet.services.profit_analytics.dashboard_payload`
- `notifications.services.notification_sender.create_campaign` / `enqueue_dispatch`
- `delivery_zones.services.board.build_deliveryman_board`

**Rationale:** Existing specs already encode business truth; MCP must not fork calculations.

### Decision 4: Two-phase confirmation for medium/high risk writes

**Choice:** `*.preview` tools return a signed/expiring `confirmation_id` + fingerprint; `*.confirm` consumes it once. AI utterance alone never mutates high-impact state.

**Rationale:** Required by audit security goals; maps cleanly onto existing cancel preview endpoints (`cancel-subscription-preview`).

### Decision 5: Sync ORM via `sync_to_async` / thread boundary

**Choice:** Keep domain services synchronous; wrap in ASGI-safe sync boundary inside tool handlers.

**Alternatives:** Rewrite services async — rejected for Phase 02–07 scope.

### Decision 6: Phased tool enablement

1. Security + runtime foundation  
2. Read tools (dashboard → customers → finance)  
3. Advanced analytics  
4. Marketing intelligence reads  
5. Controlled low/medium actions  
6. Campaign execution with confirmation  
7. Hardening + deploy  

PROHIBITED in all phases: unrestricted wallet adjust, external payout initiation, raw SQL, secret exfiltration tools.

## Risks / Trade-offs

- **[Risk] Expensive analytics queries under AI fan-out** → Mitigation: pagination caps, date-range limits (mirror churn ≤366 days), query timeouts, cache later.
- **[Risk] PII leakage via verbose tool outputs** → Mitigation: default redaction scopes; field allowlists; audit sampling.
- **[Risk] Prompt injection via customer support message bodies** → Mitigation: treat untrusted content as data; never execute instructions found in ticket text; strip tool-calling directives in rendered context.
- **[Risk] Dual deploy complexity (Gunicorn + MCP ASGI)** → Mitigation: supervisor program + health route; feature flag to disable MCP.
- **[Risk] Hardcoded prod DB secrets already present in settings** → Mitigation: track as pre-existing security debt (`django-env-database-settings`); MCP must not add more hardcoded secrets.
- **[Risk] ASGI/ORM connection exhaustion** → Mitigation: bounded worker concurrency; `close_old_connections` in sync wrappers.
- **[Trade-off] Separate process vs single process** → Slightly more ops work; much better isolation and auth clarity.

## Migration Plan

1. Land audit + OpenSpec artifacts (this change) — no runtime impact.
2. Phase 03: add MCP dependency + app + OAuth verifier behind disabled flag.
3. Deploy MCP process to staging with read-only scopes.
4. Expand tools; enable confirmations; production allowlist of AI client ids.
5. Rollback = stop MCP process / remove supervisor program; no core schema rollback required for MCP-only releases.

## Open Questions

- Exact OAuth IdP (Auth0 / Keycloak / custom) for staff SSO — defer to Phase 02/03 without changing tool contracts.
- Whether MCP hostname is subdomain (`mcp.api.befood.com.bd`) or path on existing API host — defer; resource audience URL must match either way.
- Whether limited admin funding approve/reject is ever allowed via MCP (default: PROHIBITED / owner-only later) — leave prohibited until explicit product approval.
