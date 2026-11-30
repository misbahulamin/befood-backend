# Spec Delta

## Purpose

Defines how the Central MCP Server runs inside the existing BeFood repository using Django settings, models, and services via a separate ASGI entrypoint, without creating a new Django project or sharing customer API failure domains unnecessarily.

## ADDED Requirements

### Requirement: Same-repository Django-backed MCP runtime
The MCP server MUST live in the existing BeFood backend repository, load `DJANGO_SETTINGS_MODULE=core.settings`, and reuse installed apps and domain services rather than creating a separate Django project.

#### Scenario: MCP process boots Django app registry
- **WHEN** the MCP ASGI process starts
- **THEN** Django settings and the app registry load successfully and domain services are importable

### Requirement: Separate ASGI entrypoint from customer HTTP
The system SHALL expose MCP over a dedicated ASGI/Streamable HTTP entrypoint process that is deployable independently from the customer-facing Gunicorn WSGI workers, while still sharing the same database and service code.

#### Scenario: Customer API restart does not require MCP code path in WSGI
- **WHEN** Gunicorn customer API workers restart
- **THEN** MCP transport is not required to be mounted inside those WSGI workers

### Requirement: Sync ORM isolation
MCP tool handlers that call synchronous Django ORM or services MUST execute those calls in a sync-compatible boundary so they do not block the ASGI event loop unsafely or corrupt connections.

#### Scenario: Read tool uses sync service safely
- **WHEN** an async MCP transport invokes a tool backed by a synchronous Django service
- **THEN** the ORM work runs in an approved sync boundary and returns a structured tool result

### Requirement: No shared unrestricted DB role escalation
The MCP runtime MUST use least-privilege database credentials appropriate for its tool set and MUST NOT require or embed Django superuser credentials for normal operation.

#### Scenario: MCP starts without superuser password
- **WHEN** operators start the MCP process with configured OAuth and DB credentials
- **THEN** the process does not need a Django superuser password to serve authenticated tools

### Requirement: Failure isolation and rollback
MCP deployment MUST be removable or disableable without migrating away BeFood core apps, and a failed MCP release MUST NOT require rolling back customer API schema that MCP did not introduce.

#### Scenario: Disable MCP process
- **WHEN** operators stop the MCP ASGI process
- **THEN** existing customer, rider, and admin HTTP APIs continue to function
