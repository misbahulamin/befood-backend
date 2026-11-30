# Tasks

## 1. Phase 01 audit deliverable

- [ ] 1.1 Write `docs/mcp/PHASE_01_AUDIT.md` with all 17 required report sections and the MCP tool inventory table, and verify the file exists with Executive Summary through Phase 02 inputs
- [ ] 1.2 Cross-check proposal/design tool reuse paths against the audit evidence section and verify cited relative paths resolve in the repo
- [ ] 1.3 Run `openspec validate befood-ai-mcp-phase-01-audit` (or equivalent status check) and verify planning artifacts are complete with no missing required specs

## 2. Phase 02 architecture planning inputs (docs only)

- [ ] 2.1 Document final hostname/resource audience options and IdP shortlist in `docs/mcp/PHASE_02_ARCHITECTURE_NOTES.md` (or audit appendix update) and verify Owner/Admin/Finance/Operations/Marketing scopes are listed
- [ ] 2.2 Publish the approved v1 read-tool and action-tool allowlists from the audit table into Phase 02 notes and verify PROHIBITED money-moving tools remain excluded
- [ ] 2.3 Record deployment topology (separate MCP ASGI process, supervisor, healthcheck) matching design Decision 1 and verify rollback = stop process only

## 3. Phase 03 MCP foundation & security (future apply)

- [ ] 3.1 Add MCP Python SDK dependency and `mcp` Django app scaffolding that loads `core.settings`, and verify Django check passes with the app installed
- [ ] 3.2 Implement Streamable HTTP ASGI entrypoint with OAuth `TokenVerifier` + Protected Resource Metadata, and verify unauthenticated `/mcp` calls return 401
- [ ] 3.3 Implement staff identity mapping, role scopes, audit log model/service, and rate limiting, and verify scope denial tests pass
- [ ] 3.4 Implement confirmation artifact issue/consume for medium/high actions, and verify replay of a used confirmation is rejected

## 4. Phase 04 core business read tools (future apply)

- [ ] 4.1 Implement dashboard, customer, subscription, and meal/order read tools wrapping existing services, and verify unit tests assert service reuse (not duplicated SQL)
- [ ] 4.2 Implement package/menu, wallet summary, and delivery board/summary read tools with pagination allowlists, and verify unsupported filters return validation errors
- [ ] 4.3 Add redaction tests proving phone/PII masking without elevated scope

## 5. Phase 05–06 analytics & marketing intelligence (future apply)

- [ ] 5.1 Implement profit, churn, zone demand, and rider productivity read tools using existing analytics services, and verify Asia/Dhaka date boundary tests
- [ ] 5.2 Implement campaign delivery metrics and lifecycle segmentation reads, returning unavailable for open/click conversion, and verify partial-result contract tests
- [ ] 5.3 Document minimum future instrumentation gaps (sessions/screen views/campaign attribution) in MCP docs and verify the gap list matches the audit

## 6. Phase 07–08 controlled actions & campaigns (future apply)

- [ ] 6.1 Implement low-risk actions (support status, profile field updates where allowed) with audits, and verify permission tests
- [ ] 6.2 Implement medium-risk preview/confirm flows for meal-off and subscription cancel via existing services, and verify cutoff/idempotency tests
- [ ] 6.3 Implement push campaign create/dispatch wrappers with broadcast confirmation reuse, and verify duplicate idempotency key behavior
- [ ] 6.4 Add explicit tests that prohibited wallet adjust/payout tools are absent

## 7. Phase 09–10 hardening & deployment (future apply)

- [ ] 7.1 Add regression suite protecting wallet charge, cancel, meal-off, and notification dispatch paths used by MCP wrappers, and verify suite passes
- [ ] 7.2 Add supervisor/nginx deploy docs and staging soak for MCP process isolation, and verify stopping MCP leaves Gunicorn APIs healthy
- [ ] 7.3 Complete security review checklist (token audience, logs without secrets, prompt-injection handling) and verify checklist signed off in docs

## Workflow follow-up

- Do not start Phases 03–10 implementation until Phase 01 audit review is accepted and `/opsx-apply` (or explicit implement request) is issued for the agreed phase slice.
- Archive this change after Phase 01 documentation tasks are complete and reviewed, or keep open if Phase 02 notes will be authored under the same change by agreement.
- Resolve open questions (IdP choice, MCP hostname, funding-approve via MCP) before enabling write tools in production.
