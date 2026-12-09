# Advanced Wallet Withdrawal — Verification Notes

Recorded against OpenSpec change `advanced-wallet-withdrawal-management`.

## Automated suite (2026-12-09)

```bash
python manage.py test \
  wallet.tests.test_withdrawal_advanced \
  wallet.tests.test_withdraw_resolution_notifications \
  wallet.tests.test_basic \
  wallet.tests.test_phone_verified_wallet_access \
  wallet.tests.test_manual_funding \
  wallet.tests.test_cancelled_subscriber_withdrawable \
  wallet.tests.test_meal_service_resume_on_approve
```

Result: **97 tests OK**.

## Scenario matrix (covered by tests)

| Scenario | Coverage |
|----------|----------|
| Active 700 / meal-stop 100 → max 600 | `WithdrawableMathTests.test_active_700_100_yields_600` |
| Unsubscribed full / liability | `WithdrawableMathTests` + `test_cancelled_subscriber_withdrawable` |
| Commission excluded | `test_manual_funding.test_withdraw_ignores_commission_for_maximum` |
| Method fields bkash/nagad/bank | `WithdrawalAccountValidationTests` |
| Fee modes 400/5/2% → 7.90; fixed 10 | `WithdrawalChargeCalculatorTests` |
| Snapshot immutability | `AdvancedWithdrawServiceTests.test_snapshot_immutable_after_fee_change` |
| Duplicate / idempotency | `test_manual_funding` withdraw idempotency + fingerprint |
| Net custody debit | `test_approve_debits_net_custody` |
| Approve float shortfall stays pending | `test_manual_funding` PlatformFloatError case |
| Reject releases gross | `test_withdraw_reserves_and_reject_releases` |
| Notifications EN/BN + no rollback | `test_withdraw_resolution_notifications` |

## OpenAPI

`python manage.py spectacular` succeeds with new customer methods/preview/withdraw fields and admin withdrawal-settings documented; recharge contracts retained.
