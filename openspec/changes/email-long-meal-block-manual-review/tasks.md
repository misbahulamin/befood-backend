# Tasks

## 1. Manual-review row collection

- [x] 1.1 Add `ManualReviewRow` (and stable `review_reason` codes) in `orders/services/long_meal_block_cancel.py`, append rows from every current manual-review branch in `_evaluate_and_act` with block days, fee/package fields, and wallet balance, and verify a service test builds one row per reason path without cancelling.
- [x] 1.2 Keep warning logs aligned with the same reason codes and verify existing cancel / due / exact-max / not-blocked tests still pass.

## 2. Admin digest email

- [x] 2.1 Extend the admin send path into one digest with separate Due and Manual review HTML tables (plus plain-text mirrors), subject/summary including due and review counts, and verify a test with only review rows sends one message containing those columns and reasons.
- [x] 2.2 Verify a test with both due and review rows sends one message, due total excludes review rows, and cancelled per-meal/free-delivery customers appear in neither section.
- [x] 2.3 Verify empty due + empty review → `email_state=not_required` and no send; non-empty review alone → `email_state=sent`; a second same-day completed pass does not send again.

## 3. Docs and command log clarity

- [x] 3.1 Update `orders/docs/backend/long-meal-block-auto-cancel.md` for the digest (review columns, when mail sends, reason codes) and verify the doc matches the service outcomes covered by the new tests.
- [x] 3.2 Confirm management-command log line still reflects `due` / `manual_review` / `email_sent` / `email_state` correctly for a review-only pass (command or service test assertion).

## Workflow follow-up

- Archive the change after review and implementation are accepted.
- Optionally sync `long-meal-block-auto-cancel` into main specs if that capability is still missing under `openspec/specs/`.
