# Tasks

## 1. Assignment helper and tests

- [x] 1.1 Add a service helper that selects active subscriptions with blank/null/empty `delivery_fee_method`, reports counts (target, already monthly, per_meal skipped, non-active excluded), and can apply a single-field update to `monthly` only — verify unit tests cover dry vs write and that `per_meal` / non-active rows are unchanged
- [x] 1.2 Assert write mode does not create `DeliveryFeePayment` rows or change `meal_period_snapshot` / fee snapshot fields — verify with assertions in the same test module

## 2. Management command and docs

- [x] 2.1 Add `orders` management command wrapping the helper with `--dry-run` (default recommended / required-first messaging) and clear stdout counts — verify `manage.py <command> --dry-run` exits 0 and prints would-update count without DB method changes
- [x] 2.2 Document the AWS production runbook (dry-run → write → verify counts; no billing charge in this step) under `orders/docs/backend/` or `wallet/docs/backend/` — verify the documented command names and flags match the implemented command

## 3. Integration check

- [x] 3.1 Run the focused test module(s) for the helper/command and confirm eligibility query used by monthly billing would include a formerly blank active after write — verify test output green and a fixture assertion that `delivery_fee_method=monthly` after assignment
