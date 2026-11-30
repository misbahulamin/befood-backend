# Spec Delta

## Purpose

Defines secure read-only MCP tools that expose BeFood operational and analytics summaries by reusing existing Django domain services, with pagination, filtering, and no unrestricted database or code execution access.

## ADDED Requirements

### Requirement: Read tools reuse authoritative domain services
Read-only MCP tools MUST obtain business data through existing BeFood domain services or approved query helpers and MUST NOT reimplement wallet, subscription, meal-charge, or churn calculations in the MCP layer.

#### Scenario: Dashboard summary uses existing builder
- **WHEN** a principal invokes the business dashboard summary read tool
- **THEN** the tool returns KPIs produced by the existing admin dashboard summary service path

### Requirement: Domain read catalog coverage
The system SHALL provide read tools covering dashboard, customers, subscriptions, orders/meals, packages/menus, wallet summaries, delivery, finance/expenses, support, and marketing/growth analytics, each with documented inputs, outputs, and required scopes.

#### Scenario: Customer list requires customer-read scope
- **WHEN** a principal without customer-read scope requests the customer directory tool
- **THEN** the tool call is denied

### Requirement: Pagination and filter allowlists
Collection read tools MUST paginate results with a default and maximum page size, MUST use deterministic ordering, and MUST reject unsupported filters rather than silently ignoring them.

#### Scenario: Unsupported filter rejected
- **WHEN** a client supplies a filter field that is not allowlisted for the tool
- **THEN** the tool returns a validation error and does not query unrestricted fields

### Requirement: No arbitrary query or code execution tools
The system MUST NOT expose tools that accept raw SQL, ORM expressions, shell commands, or arbitrary Python for execution.

#### Scenario: Raw SQL tool absent
- **WHEN** an AI client enumerates available MCP tools
- **THEN** no tool accepts raw SQL or arbitrary code execution parameters

### Requirement: Analytics timezone Asia/Dhaka
Analytics and date-bounded read tools MUST interpret business dates and day boundaries in Asia/Dhaka unless an explicit documented override is provided.

#### Scenario: Daily revenue uses Dhaka business date
- **WHEN** a principal requests daily revenue for a calendar date
- **THEN** aggregation uses Asia/Dhaka day boundaries consistent with existing profit analytics services

### Requirement: Missing instrumentation marked unavailable
When a requested metric cannot be computed from existing stored data (for example campaign click conversion or general app session analytics), the tool MUST return an explicit unavailable or partial result rather than fabricating values.

#### Scenario: Campaign open rate unavailable
- **WHEN** a principal requests push campaign open or click conversion metrics that are not stored
- **THEN** the response states the metric is unavailable and provides delivery totals that do exist
