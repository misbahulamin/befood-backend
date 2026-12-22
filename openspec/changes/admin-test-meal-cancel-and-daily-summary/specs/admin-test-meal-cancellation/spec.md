# Spec Delta

## Purpose

Lets verified admins cancel Test Meal orders through the admin web API so ops can void ineligible or customer-requested orders without using the customer-scoped cancel route.

## ADDED Requirements

### Requirement: Admin cancel endpoint exists under web orders
The system SHALL expose `POST /api/v1/web/orders/test-meals/orders/{public_id}/cancel/` for verified admins. The route MUST be registered alongside existing admin Test Meal list/detail/payment routes and MUST NOT require customer ownership of the order.

#### Scenario: Verified admin cancels a cancellable order
- **WHEN** a verified admin POSTs cancel for a Test Meal that is `confirmed` or `preparing` and whose cancel window is still open
- **THEN** the response is `200`
- **AND** the order `order_status` is `cancelled`
- **AND** `cancelled_at` is set
- **AND** the response body matches the admin Test Meal detail shape

#### Scenario: Unauthenticated or non-admin is rejected
- **WHEN** an unauthenticated client or non-verified-admin POSTs the admin cancel path
- **THEN** the request is rejected with `401` or `403`
- **AND** the order status is unchanged

### Requirement: Optional cancellation reason is persisted
The cancel request MAY include `{ "reason": "..." }`. When provided, the system SHALL store it on `cancellation_reason`. When omitted, the system SHALL still cancel successfully with an empty or default admin reason string that does not block the mutation.

#### Scenario: Reason provided
- **WHEN** admin cancel includes a non-empty `reason`
- **THEN** the cancelled order’s `cancellation_reason` equals that trimmed reason

#### Scenario: Reason omitted
- **WHEN** admin cancel is posted with an empty body
- **THEN** the order is still cancelled
- **AND** the response remains a successful admin detail payload

### Requirement: Cancel eligibility matches operational cancel rules
Admin cancel SHALL reject orders that are not cancellable by status or that are at/after the meal-off cancel deadline for the order’s `service_date` + `meal_period`, using the same Test/Guest order-window semantics as customer Test Meal cancel (`now >= deadline` closed). The system MUST return a structured error with a stable `error_code` such as `ORDER_NOT_CANCELLABLE` or `CUTOFF_PASSED` (HTTP `422` for validation failures).

#### Scenario: Already cancelled order
- **WHEN** admin cancel is attempted on an order already in `cancelled` status
- **THEN** the API returns a validation error with `ORDER_NOT_CANCELLABLE` (or equivalent)
- **AND** no second cancel side effects occur

#### Scenario: Cutoff passed
- **WHEN** admin cancel is attempted after the order’s meal-off cancel deadline
- **THEN** the API returns a validation error with `CUTOFF_PASSED`
- **AND** the order remains in its prior status

#### Scenario: Delivered or failed order
- **WHEN** admin cancel is attempted on `delivered` or `failed` status
- **THEN** the API returns a validation error with `ORDER_NOT_CANCELLABLE` (or equivalent)

### Requirement: Cancel frees quota and records skip/analytics side effects
Successful admin cancel SHALL free lifetime Test Meal quota the same way customer cancel does (cancelled orders do not consume quota) and SHALL skip linked scheduled deliveries with an admin skip source. The system SHALL emit the existing Test Meal cancelled analytics event when cancel succeeds.

#### Scenario: Quota restored after admin cancel
- **WHEN** a customer’s only non-cancelled Test Meal is cancelled by admin
- **THEN** that customer’s remaining lifetime quota reflects the cancelled order no longer counting

### Requirement: Customer cancel path remains unchanged
Customer Test Meal cancel at `POST /api/v1/test-meals/orders/{public_id}/cancel/` SHALL continue to require verified customer ownership. Admin cancel MUST NOT replace or break that route.

#### Scenario: Customer cancel still works
- **WHEN** the owning verified customer cancels via the customer Test Meal cancel path before deadline
- **THEN** the order cancels successfully as before
- **AND** the admin cancel path remains a separate URL
