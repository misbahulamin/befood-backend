# Spec Delta

## Purpose

Defines the mobile subscription confirmation contract for selecting an enabled delivery fee method with backend-priced amounts while preserving existing lunch/dinner/both meal-period selection.

## ADDED Requirements

### Requirement: Mobile shows delivery fee method selection after meal period
After the customer selects lunch, dinner, or both, the mobile subscription confirmation screen SHALL present selection cards for each currently enabled delivery fee method using amounts returned by the backend estimate API.

#### Scenario: Both methods enabled
- **WHEN** the estimate API returns enabled per-meal and monthly methods with priced amounts
- **THEN** the mobile UI shows both cards with those amounts and does not hardcode fee values

#### Scenario: Only per-meal enabled
- **WHEN** only the per-meal method is enabled
- **THEN** the mobile UI shows only the per-meal option

### Requirement: Monthly Both copy discloses billing-time count
For monthly Both estimates, the mobile UI MUST display that the final monthly fee may follow the eligible subscriber count at billing time when the backend indicates estimate-vs-final variance.

#### Scenario: Estimate notice shown
- **WHEN** the estimate response includes a billing-time finalization notice for Both monthly
- **THEN** the confirmation screen shows that notice to the customer before confirm

### Requirement: Confirm persists selected method
On successful subscribe, the mobile client MUST send the selected delivery fee method and the backend MUST persist it so later login or refresh still reflects the same method on the subscription.

#### Scenario: Method survives app restart
- **WHEN** a customer confirms with monthly method and later reopens the app
- **THEN** subscription detail APIs continue to report monthly as the stored delivery fee method
