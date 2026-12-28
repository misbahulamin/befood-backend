# Spec Delta

## ADDED Requirements

### Requirement: Registration accepts optional attribution fields without requiring profile fields
Customer registration MUST continue to require only email and password for the minimal contract, and SHALL accept optional documented attribution fields (registration source/platform, device/app or browser metadata, referral/UTM) without making onboarding profile fields required. Attribution fields MUST NOT include passwords, OTPs, or payment credentials.

#### Scenario: Email password plus mobile_app attribution
- **WHEN** a client posts email, password, and `registration_source=mobile_app` without first_name/phone
- **THEN** registration proceeds under the existing minimal-field rules and attribution is accepted for persistence by the registration pipeline

#### Scenario: Attribution does not require legacy profile fields
- **WHEN** a client sends attribution metadata without occupation or is_bachelor
- **THEN** the system does not reject registration for missing those profile fields
