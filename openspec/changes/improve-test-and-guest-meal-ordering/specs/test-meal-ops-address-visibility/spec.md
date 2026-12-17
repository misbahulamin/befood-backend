# Spec Delta

## Purpose

Ensures Admin Test Meal and Guest Meal management surfaces show address completion and cancellation metadata without treating missing address as a fulfillment block or alternate order status.

## ADDED Requirements

### Requirement: Admin sees address completion separately from order status

Admin Test Meal list/detail (and Guest Meal where address applies) MUST expose whether a delivery address is added, and when it was completed when available, alongside order confirmation time, payment status, order status, and cancellation fields. Address Not Added MUST NOT be presented or interpreted as order pending.

#### Scenario: Confirmed order without address visible in admin

- **WHEN** a Test Meal is confirmed without an address
- **THEN** Admin Test Meal management shows the order immediately with order status confirmed (or normal processing status) and address completion = Not Added

#### Scenario: Address metadata after assignment

- **WHEN** an address is later assigned to that order
- **THEN** Admin shows address completion = Added with completion timestamp when tracked, without changing the historical confirmation timestamp semantics

### Requirement: Admin cancellation and refund visibility

Admin Test/Guest Meal management MUST show cancellation status and, when cancelled, cancelled at / cancelled by and refund status when applicable, using existing status architecture rather than inventing parallel fulfillment states.

#### Scenario: Cancelled guest meal shows refund status

- **WHEN** a Guest Meal was cancelled with a wallet refund
- **THEN** admin detail shows cancelled status, cancel timestamp, and refund status consistent with wallet records

### Requirement: Kitchen and ops do not treat missing address as cook block

Kitchen preparation and normal order processing MUST continue for confirmed Test Meals that lack an address. Only delivery dispatch (or equivalent delivery-start gate) MAY require address presence.

#### Scenario: Kitchen includes address-incomplete confirmed test meal

- **WHEN** a confirmed Test Meal without address is otherwise eligible for kitchen cooking lists
- **THEN** it is not excluded solely because address is missing
