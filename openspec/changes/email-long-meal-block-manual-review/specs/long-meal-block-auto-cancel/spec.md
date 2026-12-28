# Spec Delta

## ADDED Requirements

### Requirement: Manual-review customers appear in the admin digest
When the pass holds an eligible customer for manual review, the system MUST keep the subscription active, MUST NOT treat them as a due row, and MUST include them in the admin email digest for that target date when at least one such customer exists.

#### Scenario: Blank method is emailed for review
- **WHEN** an eligible customer has no delivery-fee method
- **THEN** the subscription stays active and that customer appears in the manual-review section of the admin email

#### Scenario: Monthly customer with no payment row is emailed for review
- **WHEN** an eligible monthly customer has no non-reversed delivery-fee payment
- **THEN** the subscription stays active and that customer appears in the manual-review section of the admin email

### Requirement: Manual-review email rows show ops facts
Each manual-review email row MUST include customer id, name, mobile, meal-block day count for the target date, delivery-fee method, package name, free-delivery flag when known, latest non-reversed payment amount, payment status, payment month, payment date when known, wallet balance, and a machine-readable review reason. The digest MUST present those fields as a clear HTML table (spreadsheet-like columns) plus a matching plain-text listing.

#### Scenario: Review row columns
- **WHEN** a customer is held for manual review because the latest payment amount is null
- **THEN** the email row shows the fields above and the review reason identifies the null-amount case

#### Scenario: Block days are visible
- **WHEN** an eligible customer is held for manual review with a block longer than the configured maximum
- **THEN** the email row shows that inclusive meal-block day count for the target date

### Requirement: Admin digest sends when due or review is non-empty
The system MUST send one admin HTML digest for the target date when the due list is non-empty, the manual-review list is non-empty, or both. When both lists are empty, the system MUST NOT send that digest. A completed pass MUST NOT send the digest again for the same target date.

#### Scenario: Only manual review
- **WHEN** the pass finds no unpaid monthly due customers and finds two manual-review customers
- **THEN** one admin email is sent and it contains those two review rows

#### Scenario: Due and review together
- **WHEN** the pass finds one unpaid monthly due customer and one manual-review customer
- **THEN** one admin email is sent containing both a due section and a manual-review section

#### Scenario: Nobody to notify
- **WHEN** the pass completes with empty due and empty manual-review lists
- **THEN** no admin email is sent

## MODIFIED Requirements

### Requirement: Unresolved fee data is held for review
The system MUST NOT cancel, and MUST NOT add a due-email row, when the delivery-fee method is blank or unrecognized, the package free-delivery flag cannot be read, a monthly customer has no non-reversed delivery-fee payment, that payment is skipped, that payment has no amount, or the payment status is otherwise unrecognized for cancel/due. It MUST record each such customer for manual review and MUST include them in the admin digest when that list is non-empty.

#### Scenario: Blank delivery-fee method
- **WHEN** an eligible customer has no delivery-fee method
- **THEN** the subscription stays active, the customer is not in the due section, and a manual-review record exists for the admin digest

#### Scenario: Monthly customer with no payment row
- **WHEN** an eligible monthly customer has no non-reversed delivery-fee payment
- **THEN** the subscription stays active, the customer is not listed as due, and a manual-review record exists for the admin digest

### Requirement: One due email or none
When the pass has at least one unpaid monthly customer or at least one manual-review customer, the system MUST send one HTML email to the existing verified-admin recipients. When it has neither, the system MUST NOT send that email.

#### Scenario: Two unpaid monthly customers
- **WHEN** the pass finds two unpaid monthly customers with amounts and no manual-review customers
- **THEN** one email is sent and it contains both due customers

#### Scenario: Nobody is due or review
- **WHEN** the pass cancels or skips customers and finds no unpaid monthly due and no manual-review customers
- **THEN** no admin email is sent

### Requirement: Due email rows show the billing facts
Each due-email row MUST include the customer name, mobile number, delivery-fee method, package name, last payment amount and date, payment month, delivered-meal count in that month, wallet balance, due amount, and payment status. The message MUST include a summary and the total due amount. Per-meal and free-delivery cancelled customers MUST NOT appear as due rows. When manual-review rows exist in the same message, they MUST appear in a separate review section and MUST NOT be mixed into the due total.

#### Scenario: Row contents and total
- **WHEN** an unpaid monthly customer is included in the email
- **THEN** that row shows the fields above and the due-section total equals the sum of the due amounts

#### Scenario: Excluded customers
- **WHEN** a per-meal or free-delivery customer is cancelled in the same pass
- **THEN** the due section does not contain a row for that customer
