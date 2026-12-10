# Legacy monthly delivery fee assignment (ops)

## Quick summary

One-shot ops tool to set `delivery_fee_method=monthly` on **active** subscriptions that still have a blank/null/empty method (legacy rows from `orders.0027_subscription_delivery_fee_method`). This makes them eligible for the existing monthly billing cron. It does **not** charge wallets, rewrite fee snapshots, change meal preference, or overwrite `per_meal`.

| Item | Value |
|------|--------|
| Command | `python manage.py assign_legacy_monthly_delivery_fee` |
| Default mode | Dry-run (no DB method writes unless `--write`) |
| Safe first step | `--dry-run` |
| Apply writes | `--write` |
| App ownership | `orders` (`CustomerSubscription.delivery_fee_method`) |

## Who runs this

Production operators on the AWS deploy host after this code is deployed. Propose/apply tooling must **not** open the production database.

## Filter (write target)

Updates only rows matching:

- `status=active`
- `delivery_fee_method` is `NULL` or empty string

Leaves unchanged:

- Active `monthly`
- Active `per_meal`
- Non-active (e.g. cancelled) blank-method rows

Persistence uses `QuerySet.update(delivery_fee_method='monthly')` only. Django’s `update()` does **not** refresh `auto_now` `updated_at`. No `DeliveryFeePayment` rows are created.

## AWS production runbook

1. Deploy the release that includes this command.
2. On the production host with production settings loaded:
   ```bash
   python manage.py assign_legacy_monthly_delivery_fee --dry-run
   ```
3. Record stdout counts:
   - `target` — would-update blank actives
   - `already_monthly` / `per_meal_skipped` / `non_active_blank_excluded`
   - `invalid_meal_period_snapshot` — read-only warning; billing may send those to review later; this command does not invent preference
4. If counts look correct, run write once:
   ```bash
   python manage.py assign_legacy_monthly_delivery_fee --write
   ```
5. Verify:
   - Re-run `--dry-run` → `target` should be `0` (or near-zero for new edge cases).
   - Sample former blank actives now have `delivery_fee_method=monthly`.
   - Monthly billing eligibility query (`status=active` + `delivery_fee_method=monthly`) includes those rows.
6. **Do not** run `process_monthly_delivery_fee_billing` as part of this assignment step. Billing remains a separate cron/ops action once automation window rules apply.

If both `--dry-run` and `--write` are passed, dry-run wins.

## Rollback note

Do not blanket-null every monthly subscription. Prefer exporting PKs from the dry-run/write window and restoring blank only for those PKs if rollback is required.

## How to verify (local)

```bash
python manage.py test orders.tests.test_legacy_monthly_delivery_fee_assignment
python manage.py assign_legacy_monthly_delivery_fee --dry-run
```

## Related

- Monthly billing cron: `python manage.py process_monthly_delivery_fee_billing`
- Backend overview: `wallet/docs/backend/automated-delivery-fee-management.md`
- Subscribe method rules: `orders/docs/backend/subscription-delivery-fee-method.md`
