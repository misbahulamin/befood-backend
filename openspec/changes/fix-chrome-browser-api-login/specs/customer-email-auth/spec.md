# Spec Delta

## MODIFIED Requirements

### Requirement: Email login requires verified credentials
The system SHALL authenticate customer email+password login using normalized email and issue an auth session token only for an existing active customer with verified email (or documented legacy handling that refuses unverified accounts without promoting them to production status via login alone). On success the system MUST return the unified auth success response and MUST establish a Django browser session for the authenticated user so cookie-capable clients retain authentication state without changing the JSON token contract used by mobile clients.

#### Scenario: Successful email login
- **WHEN** a verified customer submits correct email (any case) and password to the customer login endpoint
- **THEN** the system responds `200` with the unified auth envelope including `token`, `user`, `customer_profile`, and `device_token_status`

#### Scenario: Successful email login also establishes browser session
- **WHEN** a verified customer successfully logs in via the customer login endpoint from a cookie-capable client
- **THEN** the system also establishes a Django authenticated session for that user in addition to returning the unified token envelope

#### Scenario: Unverified or pending-only email cannot obtain a production session via login alone
- **WHEN** a client attempts login for an email that is only pending registration or is an unverified legacy account that is not eligible
- **THEN** the system does not issue a successful production session token as if the account were fully verified, and returns the existing documented error behavior for that case
