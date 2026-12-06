# Spec Delta

## ADDED Requirements

### Requirement: Frontend documentation covers delivery area audience filters

The admin push notification frontend documentation MUST describe the three delivery area filters on the Send page Audience → Filter tab:

- Delivery zone — multi-select of active `DeliveryZone` records
- Location — multi-select of active `DeliveryLocation` records, dependent on the selected zones
- Sub-location — multi-select of active `DeliverySubLocation` records, dependent on the selected locations

The documentation MUST specify:

- the dependent loading and pruning rules: selecting zones narrows locations, selecting locations narrows sub-locations, and removing a parent removes child selections that no longer belong to it;
- that multiple values may be selected at each level;
- that area filters combine with the existing Active account, Active subscription, Has wallet, Email verified, and Registration date filters;
- the exact request filter keys `zone_public_ids`, `location_public_ids`, and `sub_location_public_ids` and the rule that multiple values are OR-ed within a level and AND-ed across levels;
- example request JSON for a combined area + account filter.

#### Scenario: Documentation shows dependent filter workflow

- **WHEN** a developer reads the admin push notification documentation
- **THEN** they find the zone → location → sub-location selection order, the multi-select behavior, and the pruning rules

#### Scenario: Documentation lists area filter keys

- **WHEN** a developer implements the filter builder
- **THEN** the documentation lists `zone_public_ids`, `location_public_ids`, and `sub_location_public_ids` with UUID list examples and combination semantics

### Requirement: Frontend documentation covers live audience preview

The admin push notification frontend documentation MUST describe the audience preview flow:

- the Send page requests `POST /api/v1/web/notifications/preview/` with the current `target` whenever a valid target exists;
- the request is debounced and cancelled/replaced when the target changes;
- the response `eligible_count` drives the Preview panel and the confirm-send modal target count;
- loading, empty, and error states are described;
- the preview is side-effect free and does not create a campaign;
- preview is available for single user, selected users, filtered audience, and broadcast targets.

#### Scenario: Documentation shows preview request and response

- **WHEN** a developer reads the documentation
- **THEN** they find a preview request example and an `eligible_count` response example

#### Scenario: Documentation explains count parity with send

- **WHEN** a developer implements the preview panel
- **THEN** the documentation states that the preview count matches the `total_targets` produced by the send endpoint for the same target

#### Scenario: Documentation covers preview error handling

- **WHEN** the preview request fails validation or the network fails
- **THEN** the documentation specifies that the Send page shows a non-blocking error and does not display a stale count as current
