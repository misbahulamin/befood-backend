# Spec Delta

## Purpose

Defines secure remote MCP authentication, authorization scopes, identity mapping, data redaction, audit logging, and backend-enforced confirmation so AI clients cannot bypass BeFood staff permissions or treat a tool call as irreversible approval.

## ADDED Requirements

### Requirement: OAuth-compatible remote MCP authentication
The system SHALL authenticate remote MCP clients with OAuth 2.1 bearer access tokens issued for the MCP resource server audience, and MUST reject tokens that fail issuer, audience, expiry, or signature validation.

#### Scenario: Valid MCP access token accepted
- **WHEN** an MCP client presents a bearer access token issued for the BeFood MCP resource with required scopes
- **THEN** the server authenticates the request and associates it with the mapped BeFood staff principal

#### Scenario: Wrong-audience token rejected
- **WHEN** an MCP client presents a token whose audience does not exactly match the MCP resource identifier
- **THEN** the server rejects the request with HTTP 401 and does not execute any tool

### Requirement: No Django admin or customer token passthrough
The system MUST NOT accept Django admin session cookies, Django superuser credentials, customer AuthSession tokens, or DRF Token values as MCP bearer credentials for remote AI clients.

#### Scenario: Customer AuthSession rejected as MCP credential
- **WHEN** a remote MCP request uses a customer AuthSession or DRF Token as the Authorization bearer value
- **THEN** the server rejects authentication and does not grant MCP scopes

### Requirement: Role and scope least privilege
The system SHALL map authenticated MCP principals to BeFood roles (at minimum Owner/Admin, Finance, Operations, Marketing-read) and MUST enforce read vs write scopes so tools outside granted scopes are unavailable.

#### Scenario: Finance-only principal blocked from delivery write tools
- **WHEN** a Finance-scoped principal requests a delivery mark-delivered action tool
- **THEN** the server denies the tool call without mutating delivery state

### Requirement: Field-level sensitive data redaction
The system SHALL redact or mask high-sensitivity customer fields (phone numbers, full addresses, payment provider references, secrets) from MCP tool outputs unless the principal holds an explicit elevated PII scope.

#### Scenario: Default admin read redacts phone
- **WHEN** a standard Operations-read principal retrieves a customer summary via MCP
- **THEN** the response omits or masks the full phone number and does not include secrets

### Requirement: Backend-enforced consequential action confirmation
The system MUST treat an AI tool invocation alone as insufficient approval for medium or high risk actions, and SHALL require a separate backend-enforced confirmation artifact (preview token or human approval record) before irreversible side effects execute.

#### Scenario: Cancel subscription without confirmation rejected
- **WHEN** an AI client calls subscription cancel without a valid confirmation artifact for that preview
- **THEN** the server refuses execution and returns a preview or confirmation-required error

### Requirement: Audit logging of MCP tool use
The system SHALL record an audit entry for every MCP tool invocation including principal identity, tool name, scope decision, confirmation status, outcome, and request correlation id, without logging secrets or full bearer tokens.

#### Scenario: Successful read tool audited
- **WHEN** an authenticated principal successfully invokes a read tool
- **THEN** an audit record is stored with tool name, principal id, success status, and correlation id

### Requirement: Rate limiting and replay protection for actions
The system SHALL rate-limit MCP tool calls per principal and MUST reject replayed consequential action confirmations after single use or expiry.

#### Scenario: Reused confirmation token rejected
- **WHEN** a confirmation artifact that already completed a consequential action is presented again
- **THEN** the server rejects the second execution as a conflict or replay
