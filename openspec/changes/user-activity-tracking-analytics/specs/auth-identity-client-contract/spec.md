# Spec Delta

## ADDED Requirements

### Requirement: Clients send registration platform context on signup
Customer auth clients (Flutter and web) MUST send documented registration platform/source context when starting registration so backend attribution can store `mobile_app` or `web_app`. Clients MUST NOT invent a second customer account when the same person later uses the other platform.

#### Scenario: Mobile signup sends mobile_app
- **WHEN** a new user registers from the Flutter app
- **THEN** the client includes `mobile_app` registration platform/source context on the registration request

#### Scenario: Web signup sends web_app
- **WHEN** a new user registers from the customer web app
- **THEN** the client includes `web_app` registration platform/source context on the registration request

### Requirement: Clients reuse shared analytics identity after auth
After successful authentication, clients MUST attach the authenticated customer session to analytics event submission and MUST continue sending any existing `anonymous_id` / `installation_id` so backend linking can associate prior anonymous activity with the same customer identity used for subscription and wallet.

#### Scenario: Post-login analytics uses same account
- **WHEN** a user browses anonymously then logs in successfully
- **THEN** the client submits subsequent analytics with the auth credential and the prior anonymous/installation identifiers rather than creating a separate analytics-only user
