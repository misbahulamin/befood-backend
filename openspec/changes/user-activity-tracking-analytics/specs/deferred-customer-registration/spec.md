# Spec Delta

## ADDED Requirements

### Requirement: Pending registration stores registration attribution
When a client starts customer registration, the system SHALL persist registration attribution on the pending registration (source `mobile_app` or `web_app`, optional platform/device/browser/UTM/referral fields as documented). Attribution MUST travel with the pending record until verification creates the permanent customer.

#### Scenario: Pending row keeps mobile_app source
- **WHEN** a client registers with platform context `mobile_app` for a new email
- **THEN** the pending registration stores `mobile_app` attribution without creating a permanent user yet

#### Scenario: Re-register keeps first attribution unless documented update rules apply
- **WHEN** a client re-registers while a non-expired pending registration exists
- **THEN** the system does not erase an already-stored registration source except under a documented compatibility rule that still preserves the earliest source once set

### Requirement: Account creation freezes attribution onto the customer
When email verification creates the permanent customer account from a pending registration, the system SHALL copy registration attribution onto the customer's immutable attribution record and MUST NOT leave the customer without a stored registration source when the pending row had one.

#### Scenario: Verify copies web_app attribution
- **WHEN** a pending registration with `web_app` attribution is successfully verified
- **THEN** the created customer permanently stores `web_app` as registration source
