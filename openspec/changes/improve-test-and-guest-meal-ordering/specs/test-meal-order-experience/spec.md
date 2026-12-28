# Spec Delta

## Purpose

Defines the improved Test Meal customer experience: menu/price preview, confirm-without-address, mandatory post-confirm address navigation, smart home routing, and deadline-gated cancellation without blocking kitchen prep.

## ADDED Requirements

### Requirement: Confirm Test Meal without delivery address

The system MUST allow a verified eligible customer to confirm a Test Meal order without supplying a delivery address. On success the order MUST be created in the normal confirmed fulfillment status, appear in Admin Test Meal management, and enter the existing kitchen/ops flow. Missing address MUST NOT set a special pending order status and MUST NOT block kitchen food preparation.

#### Scenario: Confirm without address succeeds

- **WHEN** a customer confirms a Test Meal with valid package, date, period, pricing, quota, and cutoff checks and omits address
- **THEN** the order is persisted as confirmed, visible to admin, and available to kitchen processing rules

#### Scenario: Address absence is not an order-status gate

- **WHEN** a confirmed Test Meal has no delivery address assigned yet
- **THEN** order status remains the normal confirmed/processing statuses and is not rewritten to pending because of address

### Requirement: Idempotent Test Meal confirm

Test Meal create/confirm MUST be idempotent for repeated client submits with the same Idempotency-Key and matching payload so duplicate confirmed orders are not created.

#### Scenario: Double tap does not duplicate

- **WHEN** the customer submits the same confirm payload twice with the same Idempotency-Key
- **THEN** only one Test Meal order exists and the second response is an idempotent replay

### Requirement: Post-confirm address completion is mandatory in the customer app

After a successful confirm without address, the customer app MUST show the bilingual success message and navigate to address add/select for that order. Until the address is saved and assigned to that order, the app MUST block bottom navigation, home navigation, and normal back navigation away from address completion. App restart MUST resume incomplete address completion from backend state.

#### Scenario: Success then forced address screen

- **WHEN** confirm succeeds without address
- **THEN** the app shows the success confirmation copy and opens address add/select for that order id

#### Scenario: Navigation blocked until address assigned

- **WHEN** address completion is incomplete for a confirmed Test Meal
- **THEN** the customer cannot navigate to other app screens until address assignment succeeds

#### Scenario: Restart resumes address completion

- **WHEN** the customer kills and reopens the app with an incomplete address assignment on a confirmed Test Meal
- **THEN** the app routes them back to address completion for that order

### Requirement: Address assignment attaches to the confirmed order

Saving or selecting an address MUST assign it to the specific confirmed Test Meal order id. Duplicate concurrent assign requests for the same order MUST NOT create conflicting assignments. Address save failure MUST allow retry. Address completion MUST NOT be required before kitchen preparation.

#### Scenario: Address assigned to order

- **WHEN** the customer selects or adds an address for order `O`
- **THEN** that address is attached to order `O` and navigation returns to normal

#### Scenario: Dispatch may require address later

- **WHEN** delivery dispatch runs for a Test Meal that still has no address
- **THEN** dispatch MUST fail or block for missing address without cancelling the confirmed order or removing it from kitchen prep history

### Requirement: Menu and price preview on Test Meal order screen

The Test Meal order screen MUST show a live menu and price preview for the selected package, date, and meal period using the existing published monthly menu and Test Meal pricing (meal price, box charge, other existing charges, total). Changing package, date, or period MUST refresh the preview. Guest Meal preview UX patterns MUST be followed; no duplicate menu system may be introduced.

#### Scenario: Period change refreshes menu

- **WHEN** the customer changes from Lunch to Dinner for a package with distinct published menus
- **THEN** the preview updates to Dinner menu items and corresponding price totals

### Requirement: Default Student package when available

Opening the Test Meal order screen MUST default the package to the Student package when that package is active and available for Test Meal, identified by a stable configuration/identifier rather than display name alone. The customer MAY select any other available package.

#### Scenario: Student package preselected

- **WHEN** Student package is active and Test Meal-eligible
- **THEN** it is selected by default on screen open

#### Scenario: Fallback when Student unavailable

- **WHEN** Student package is inactive or not Test Meal-eligible
- **THEN** another available package is selectable and ordering is not blocked solely by missing Student default

### Requirement: Smart Test Meal home navigation

Home Test Meal entry MUST route by customer state: incomplete address completion → address screen; any active (not delivered/cancelled/failed) Test Meal → order history with active orders first; no active order and remaining quota → order screen (history still reachable); quota exhausted → history with bilingual quota-reached message and no new order entry. Quota limits MUST come from backend settings.

#### Scenario: Active order opens history

- **WHEN** the customer has a confirmed or in-progress Test Meal and address is complete
- **THEN** tapping Test Meal opens order history with that active order prioritized

#### Scenario: Quota exhausted opens history only

- **WHEN** Test Meal quota remaining is zero
- **THEN** tapping Test Meal opens history with the quota limit message and does not open a new order form

### Requirement: Customer can cancel Test Meal before Meal OFF deadline

A customer MUST be able to cancel an eligible active Test Meal while business time is strictly before that order’s meal-period Meal OFF deadline. The backend MUST re-validate the deadline on cancel.

#### Scenario: Cancel before lunch deadline

- **WHEN** a Lunch Test Meal for date `D` exists and business time is before Lunch OFF on `D`
- **THEN** the customer can cancel it after confirmation dialog and the order becomes cancelled

### Requirement: Test Meal cancel rejected at or after deadline

At or after the meal-period Meal OFF deadline, Test Meal cancellation MUST be rejected by the backend even if the client UI was stale, and the client MUST show the bilingual deadline-passed message.

#### Scenario: Cancel at or after deadline rejected

- **WHEN** business time is at or after Lunch OFF for that Lunch order
- **THEN** cancellation is rejected and the client shows the bilingual deadline-passed message

### Requirement: Non-cancellable Test Meal statuses reject cancel

Delivered, cancelled, and other non-cancellable Test Meal statuses MUST reject cancel requests.

#### Scenario: Non-cancellable status rejected

- **WHEN** the order is already delivered or cancelled
- **THEN** cancel is rejected

### Requirement: Test Meal cancel side effects follow existing rules

Successful Test Meal cancel MUST apply existing payment/refund/quota/kitchen demand rules without duplicate financial transactions. Cancelled Test Meals MUST continue existing lifetime quota accounting (no new restore rule invented here).

#### Scenario: Cancel does not invent quota restore

- **WHEN** a confirmed Test Meal is cancelled before deadline under existing lifetime quota rules
- **THEN** quota used is not restored solely because of this cancel unless a pre-existing product rule already requires restore
