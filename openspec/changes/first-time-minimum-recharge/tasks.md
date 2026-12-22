# Tasks

## 1. Backend resolver and funding enforcement

- [x] 1.1 Add centralized `resolve_recharge_minimum(wallet)` (or equivalent) that returns first-time flag, effective minimum, and regular minimum from live `OrderWalletSettings` + completed `type=recharge` history; verify unit tests cover first-time, returning, referral/refund/adjustment-only wallets, and dynamic threshold values
- [x] 1.2 Update `request_recharge` to validate against effective minimum under wallet `select_for_update`, and block a second pending recharge with `amount < regular_minimum` while one such pending exists; verify service tests for accept/reject boundaries and concurrent below-regular pending rejection
- [x] 1.3 Add approve-time guard so a pending below-regular recharge cannot complete if another completed recharge already exists; verify race/second-approve rejection test without changing normal first approve credit behavior
- [x] 1.4 Ensure `RECHARGE_BELOW_MINIMUM` responses report the effective minimum applied; verify API/error contract assertions in wallet recharge tests

## 2. Customer wallet API contract

- [x] 2.1 Extend customer wallet summary serializer with additive `is_first_time_recharge` and `effective_minimum_recharge_amount` while keeping `minimum_recharge_amount` as the admin regular value; verify GET wallet response snapshots/assertions for first-time and returning customers
- [x] 2.2 Update wallet OpenAPI helpers and `wallet/docs/frontend/` (plus backend tech note if required by project docs rules) for the new fields and effective-minimum behavior; verify docs match serializer field names and examples
- [x] 2.3 Extend/adjust `wallet/tests/test_minimum_recharge.py` (or new focused module) for first-time, returning, rejected/failed pending, dynamic admin thresholds, and non-recharge credits; verify `python manage.py test wallet.tests...` for the touched modules passes

## 3. Customer web app

- [x] 3.1 Update `befood-frontend` wallet types/hooks to parse `is_first_time_recharge` and `effective_minimum_recharge_amount`; verify TypeScript types compile and unit tests for mapping pass
- [x] 3.2 Update recharge form/stepper validation and display to use effective minimum; show bilingual first-time message only when first-time; verify component/unit tests and that returning customers do not see the banner
- [x] 3.3 Map backend below-minimum errors to the effective amount shown; verify error-mapping tests cover updated payload

## 4. Flutter mobile app

- [x] 4.1 Update wallet DTO/domain models to carry first-time flag and effective minimum (safe fallbacks); verify DTO parsing tests
- [x] 4.2 Update recharge amount step + i18n (EN/BN) to validate/display effective minimum and show the first-time info copy when applicable; verify widget/presentation tests
- [x] 4.3 Refresh wallet after successful approval/navigation so UI switches to regular minimum; verify cubit/flow test or documented manual QA step in frontend wallet docs

## 5. Integration safety checks

- [x] 5.1 Run targeted backend suite (`wallet` minimum/funding related tests + `python manage.py check`) and confirm existing non-recharge paths (referral, refund, meal payment) remain untouched by assertions or unchanged call sites
- [x] 5.2 Confirm no Django model migration is required for the default history-derived approach (`makemigrations --check --dry-run` shows none for this feature); if a denormalized flag is later approved, stop and revise design before adding migration
