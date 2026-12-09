# Spec Delta

## Purpose

Enable Chrome and other cookie-capable clients to establish and retain authenticated API state via Django session cookies after customer login, while coexisting with Flutter’s existing Token / AuthSession header authentication without contract breakage.

## ADDED Requirements

### Requirement: Successful customer login establishes browser session
On successful customer email login that issues an auth session token, the system SHALL also establish a Django authenticated session (session cookie) for the same user so cookie-capable browsers retain authentication state.

#### Scenario: Chrome login sets session cookie
- **WHEN** a verified customer successfully posts email and password to the customer login endpoint from a browser client that accepts cookies
- **THEN** the response is `200` with the existing unified token envelope and a session cookie identifying the authenticated user is set

#### Scenario: Subsequent cookie-authenticated request succeeds
- **WHEN** the same browser client, after successful login and without sending an Authorization header, calls an authenticated customer endpoint such as `me` while presenting the session cookie
- **THEN** the system authenticates the request as that customer and returns a successful response

### Requirement: DRF recognizes session authentication after token authenticators
The API authentication stack MUST continue to accept `Authorization: Token <key>` AuthSession (and legacy Token) credentials and MUST also accept Django session authentication for cookie-capable clients. Token-header authentication MUST take precedence when both a valid Authorization token and a session cookie are present.

#### Scenario: Token header still authenticates without cookies
- **WHEN** a client sends a valid `Authorization: Token <key>` and no session cookie
- **THEN** the request authenticates successfully using the auth session token

#### Scenario: Session cookie authenticates without Authorization header
- **WHEN** a client sends a valid Django session cookie for a logged-in customer and no Authorization header
- **THEN** the request authenticates successfully using the session

#### Scenario: Token wins over conflicting session
- **WHEN** a request includes both a valid Authorization token for user A and a session cookie for user B
- **THEN** the system authenticates as user A

### Requirement: Browsable API reflects authenticated user
After a successful browser login that established a Django session, DRF Browsable API views MUST show the authenticated customer (not anonymous) for subsequent requests that carry that session cookie.

#### Scenario: Browsable API shows logged-in user
- **WHEN** an operator logs in via the customer login API in Chrome and then opens a Browsable API page that requires authentication using the same session
- **THEN** the page reflects the authenticated user rather than an anonymous visitor

### Requirement: Logout clears browser session
Customer logout of the current device MUST clear the Django session cookie authentication state in addition to revoking the current AuthSession token when token auth was used.

#### Scenario: Logout then cookie request is unauthenticated
- **WHEN** a browser-authenticated customer logs out successfully and then calls `me` with only the previous session cookie and no Authorization header
- **THEN** the system responds `401` (or otherwise treats the caller as unauthenticated)

#### Scenario: Re-login after logout restores session
- **WHEN** the same customer logs in again after logout
- **THEN** a new auth session token is issued and a new Django session cookie authenticates subsequent cookie-only requests

### Requirement: Local HTTP allows session cookies in Chrome
In local/development configurations that serve the API over plain HTTP (for example `http://localhost`), session and CSRF cookies MUST be configurable so Chrome can store them. Production HTTPS deployments MUST continue to use secure cookies.

#### Scenario: Localhost HTTP login stores session cookie
- **WHEN** a developer logs in against a local HTTP API with cookie-secure flags appropriate for non-HTTPS DEBUG
- **THEN** Chrome stores the session cookie and subsequent same-origin cookie requests are authenticated

### Requirement: Mobile token contract unchanged
Browser session support MUST NOT change the customer login endpoint path, successful JSON response keys required by the unified auth envelope, token string format, or the requirement that Flutter clients authenticate with `Authorization: Token <key>`.

#### Scenario: Flutter-style token login response shape
- **WHEN** a mobile client posts valid credentials to the customer login endpoint
- **THEN** the `200` body still includes at least `token`, `user`, `customer_profile`, and `device_token_status` with a usable opaque token value
