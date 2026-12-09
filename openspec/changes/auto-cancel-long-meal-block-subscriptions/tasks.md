# Tasks

## 1. Maximum meal-block setting

- [x] 1.1 Add `OrderWalletSettings.max_meal_block_days` (integer, minimum 1, default 45) and a migration. Verify `OrderWalletSettings.load()` on an empty table returns 45 and an existing row gains 45 without changing the three money thresholds.
- [x] 1.2 Accept the field on `OrderWalletSettingsSerializer` and `update_order_wallet_settings`. Reject 0, negatives, and non-integers with the current validation error shape, and do not include the field in the money-threshold ordering check. Verify admin `GET`/`PATCH /api/v1/web/orders/order-wallet-settings/` tests: default 45, patch to 30, reject 0 with the stored value unchanged, and a days-only patch still succeeds when the money thresholds stay ordered.
- [x] 1.3 Update the admin order-wallet settings OpenAPI description and examples, `orders/docs/frontend/` for this field, and Django admin if that model lists fields explicitly. Verify the schema example includes `max_meal_block_days` and the frontend note shows the request field, the day-count meaning, and that customers are not required to display it.

## 2. Admin Settings control

- [x] 2.1 In `befood-frontend`, add `max_meal_block_days` to `orderWalletSettingsTypes.ts` and the Admin Settings form next to the wallet thresholds: integer day count, label that it is not a BDT amount, block 0 before save, and send it on the existing order-wallet settings update. Verify `adminOrderWalletSettingsApi.test.ts` (or the settings form test) covers a successful save of 60 and that 0 is not submitted as a stored value.

## 3. Cancel pass and due email

- [x] 3.1 Add `LongMealBlockCancelRun` (unique `target_date`, status, counts, `email_state`, error text) and `orders/services/long_meal_block_cancel.py`. Re-check the live block under the subscription lock, use inclusive business days, and call `cancel_subscription` with `cancel_source=system`, `reason_code=other`, and the long-block reason text. Do not debit the wallet or write `DeliveryFeePayment` rows. Verify a service test that a 46-day per-meal block cancels once, a second call does not cancel again, the wallet balance is unchanged, and a cancellation audit row exists.
- [x] 3.2 Implement the fee matrix from the design: free delivery cancels with no payment check; `per_meal` cancels with no monthly check; `monthly` cancels only when the latest non-reversed `DeliveryFeePayment` is `paid`; unpaid statuses with an amount stay active and become email rows; blank method, missing package flag, missing payment, `skipped`, or null amount are manual-review logs and are not cancelled or emailed. Verify service tests for those six outcomes, plus a block of exactly 45 days and a customer who is not currently blocked.
- [x] 3.3 Send one HTML email through `resolve_funding_admin_emails()` only when the due list is non-empty, with the summary, total due, and the required columns (name, mobile, method, package, last payment amount and date, payment month, delivered meals in that month, wallet balance, due amount, status). Escape row text. Verify a mail test that two unpaid monthly customers produce one message and the summed total, per-meal and free-delivery customers are absent, an empty due list sends nothing, and a resumed run with `email_state=sent` does not send a second message.
- [x] 3.4 Write `orders/docs/backend/long-meal-block-auto-cancel.md` with the eligibility rule, fee matrix, schedule gate, email columns, and manual-review cases. Verify the doc matches the service outcomes covered by the tests in this group.

## 4. Schedule gate

- [x] 4.1 Add `cancel_long_meal_block_subscriptions` so it no-ops before `dinner_off_time` minus one hour in `MealOffSettings.timezone`, runs one pass for that business date at or after the gate, and does not backfill an earlier missed date while still before today's gate. Verify command tests: dinner off 16:00 at 14:59 does nothing; 15:00 runs; changing dinner off to 18:30 does not run at 15:00 and does run at 17:30; a missed yesterday does not cancel when today is still before the gate; a second invocation the same date does not cancel or email again.

## 5. Managed cron

- [x] 5.1 Add LF `scripts/cron/run_cancel_long_meal_block_subscriptions.sh` using `_cron_env.sh`, non-blocking flock, and a log under `logs/`. Register one `* * * * *` line in `install_managed_cron.sh` inside the managed block, without removing existing jobs or editing deploy YAML. Verify `bash -n` on the wrapper, the file has LF endings, and the installer text contains the wrapper path exactly once.

## 6. Regression check

- [x] 6.1 Run the new settings, cancel-pass, email, and schedule tests together with the existing subscription-cancel cutoff tests and one existing monthly delivery-fee billing test. Verify those modules pass and no test shows a new wallet debit or a changed per-meal or monthly billing assertion.
