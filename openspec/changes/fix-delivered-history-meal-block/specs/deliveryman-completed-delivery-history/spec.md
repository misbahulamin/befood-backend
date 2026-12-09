# Spec Delta

## Purpose

Keeps successfully completed deliveryman deliveries as permanent operational history so riders can always see stops they already marked delivered, independent of later meal eligibility changes.

## ADDED Requirements

### Requirement: Completed deliveries remain on Delivered board
When a delivery stop has status `delivered`, `GET /user_management/deliveryman/deliveries/today-board/?status=delivered` SHALL include that stop for the logged-in deliveryman’s assigned zone and active meal window even if the customer later has `meal_service_blocked_low_balance=true`, an inactive subscription, or other future meal ineligibility. Response shape MUST remain unchanged.

#### Scenario: Mark delivered then post-charge meal-stop still lists history
- **WHEN** a rider successfully marks a zone customer’s active-period stop delivered and the post-charge meal-stop evaluation sets `meal_service_blocked_low_balance=true`
- **THEN** a subsequent today-board request with `status=delivered` still returns that delivery row (same `delivery_public_id`) under the active period locations

#### Scenario: Pre-existing delivered row survives later meal block
- **WHEN** an `OrderDelivery` is already `delivered` for the active service date and meal period and the customer’s meal-service block flag is set afterward without changing delivery status
- **THEN** the delivered today-board continues to list that row and includes it in period and top-level delivered counts

### Requirement: Today-summary delivered counts include blocked completed stops
`GET /user_management/deliveryman/deliveries/today-summary/` SHALL count `delivered` stops (and their meal-box delivered quantities) even when the customer is currently low-balance meal-stop blocked. Pending/scheduled counts MUST continue to omit blocked customers’ pending stops.

#### Scenario: Delivered KPI does not drop after meal-stop
- **WHEN** a rider completes a delivery that triggers meal-stop and refreshes today-summary
- **THEN** `delivered` (and delivered meal-box metrics derived from that stop) still include the completed stop
- **AND** that customer’s future `scheduled` stops are not counted in `pending`

### Requirement: Delivery status is independent of meal eligibility
The system MUST treat delivery completion status and customer meal eligibility as separate concerns: once a stop is successfully `delivered`, meal-stop, wallet balance, or subscription changes MUST NOT remove, rewrite, or hide that completed record from deliveryman delivered history for the same service date and active period scope.

#### Scenario: Meal block does not rewrite completed status
- **WHEN** a completed delivery’s customer becomes meal-stop blocked
- **THEN** the delivery remains `delivered` and remains visible on deliveryman delivered history for that active window
- **AND** no API behavior deletes or converts that completed row solely because of the meal-stop flag
