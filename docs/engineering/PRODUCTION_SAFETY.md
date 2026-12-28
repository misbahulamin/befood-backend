# Production safety rules

These rules protect customers, wallet balances, subscriptions and daily deliveries. They apply to
people and to AI agents. An exception needs the owner's explicit approval, given for that change.

## Never without explicit approval

- Merge or push to `main`, or start the deploy workflow by hand. Both deploy to production.
- Connect to the production database or server, even for reading.
- Run a data migration, backfill, repair command or bulk update on production data.
- Change cron schedules, cutoff times, prices, fees, thresholds or commission percentages.
- Enable delivery fee automation, or any other flag that starts charging customers.
- Send bulk email, SMS or push notifications.
- Rotate a credential. Changing one in the wrong order can stop the service.

## Money

- Change balances only through the ledger and funding services. They lock the wallet row, write a
  transaction and enforce the idempotency key.
- Every debit, credit and reversal has a deterministic idempotency key, so a retry is harmless.
  Keep keys within the column's maximum length and test them on PostgreSQL.
- Ledger rows are append-only. Correct a mistake with a compensating entry.
- A delivery status change and its wallet charge succeed or fail together.
- Do not catch a broad exception inside `transaction.atomic()` and carry on.
- Validate money code with concurrent and repeated calls, not only the happy path.

Read-only checks, useful before and after a release that touches money:

```bash
python manage.py verify_wallet_balance_consistency
python manage.py audit_wallet_accounting
python manage.py auto_deliver_meals --help      # has a --dry-run mode
```

Read a command's code before its first use, and confirm that it does not write.

## API compatibility

- Installed mobile apps cannot be updated at once. Support them until the owner retires a version.
- A new request field is optional, with a default that keeps the old behaviour.
- Do not remove, rename or change the type or meaning of a response field, status or error code.
- To retire something: add the new form, ship clients that use it, confirm that old versions are
  gone, and only then remove it.
- Release the backend first and the clients second.

## Migrations

- Use expand, migrate, contract. Never drop or rename a column in the release that stops using it.
- A new column is nullable or has a default. A new constraint is preceded by a check that existing
  rows satisfy it.
- Keep data migrations separate from schema migrations, idempotent and in batches.
- Take a database snapshot before a migration that changes existing data or drops anything.
- State in the pull request how to go back.

## Release window

Meal automation runs at fixed times (Asia/Dhaka). Avoid releasing from 30 minutes before to
30 minutes after these:

| Time | Job |
| --- | --- |
| 00:00 | Lunch meal-off cutoff (default) |
| 04:00 | Create upcoming subscription deliveries |
| 08:00 and 20:00 | Wallet thresholds and meal stop |
| 08:30, 14:30, 18:30 | Monthly delivery fee (within the billing window) |
| 15:00 | Lunch delivered and charged |
| 16:00 | Dinner meal-off cutoff (default) |
| 23:00 | Dinner delivered and charged |

Cutoffs are configurable, so check the current values.

## Before merging

- [ ] Tests for the change pass, on PostgreSQL too when it touches money, orders or locks
- [ ] No new failures compared with `main`
- [ ] `check` and `makemigrations --check --dry-run` are clean
- [ ] Mobile app and web client compatibility checked
- [ ] Migration and rollback described in the pull request
- [ ] No secret, customer data or database file in the diff
- [ ] Owner approved the merge and its time

## After deploying

- The deploy workflow finished successfully, and the API answers.
- Login, home, wallet and subscription screens load for a test customer.
- The next scheduled job ran, and its log has no errors.
- If something is wrong, stop and tell the owner. Prefer reverting the commit through a pull
  request. Do not reverse a migration on production without a snapshot and approval.
