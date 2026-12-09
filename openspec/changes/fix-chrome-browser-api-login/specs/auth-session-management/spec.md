# Spec Delta

## ADDED Requirements

### Requirement: Concurrent browser and mobile sessions
The system SHALL allow the same customer to hold an active AuthSession token on a mobile client and a Django browser session simultaneously without either login automatically revoking the other.

#### Scenario: Mobile token remains valid after browser login
- **WHEN** a customer is authenticated on Flutter with token A and later logs in successfully from Chrome establishing a browser session (and a new AuthSession token B)
- **THEN** token A continues to authenticate mobile requests until explicitly revoked by logout or a documented security revoke event

### Requirement: Current logout clears Django session when present
When a customer completes current-device logout, the system MUST clear any Django session authentication for that request/response in addition to revoking the current AuthSession (or legacy Token) as already required.

#### Scenario: Cookie-only client after current logout
- **WHEN** a customer authenticated via Django session cookie (with or without Authorization header) calls current-device logout successfully
- **THEN** subsequent cookie-only requests from that browser are unauthenticated and any presented AuthSession for that current device is revoked

## MODIFIED Requirements

### Requirement: Current-device logout
The system SHALL provide a default customer logout endpoint that revokes only the **current** auth session so other devices remain signed in. Subsequent requests with the revoked token MUST fail with `401`. When a Django session is present for the logging-out request, the system MUST also clear that browser session so cookie-only follow-up requests are unauthenticated, without revoking AuthSessions belonging to other devices.

#### Scenario: Logout current leaves other sessions active
- **WHEN** a customer is authenticated on device A and device B with distinct sessions and calls logout on device A
- **THEN** device A’s token is unauthorized and device B’s token continues to authenticate

#### Scenario: Browser logout does not revoke other device tokens
- **WHEN** a customer logs out from Chrome after also holding a separate mobile AuthSession
- **THEN** the Chrome session/cookie auth is cleared and only the AuthSession associated with the Chrome logout request is revoked, while the mobile AuthSession remains valid

### Requirement: Current authenticated customer profile
The system SHALL expose a current-user (`me`) endpoint that returns the authenticated customer’s identity summary when the caller is authenticated via a valid AuthSession / Token header **or** a valid Django session cookie, and rejects unauthenticated callers with `401`.

#### Scenario: Me with valid token
- **WHEN** a customer calls `me` with a valid auth token
- **THEN** the system returns `200` with the customer user summary

#### Scenario: Me with valid browser session cookie
- **WHEN** a customer calls `me` with a valid Django session cookie and without an Authorization header
- **THEN** the system returns `200` with the customer user summary

#### Scenario: Me without token
- **WHEN** a client calls `me` without valid authentication
- **THEN** the system responds `401`
