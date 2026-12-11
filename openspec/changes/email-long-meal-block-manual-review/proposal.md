# Proposal

## Why

The long meal-block auto-cancel cron already evaluates over-blocked active subscribers and emails admins only for unpaid monthly delivery-fee **due** rows. Customers held for **manual review** (blank method, missing package flag, missing/skipped/null payment, etc.) stay subscribed with no admin notification—ops only see a count in cron logs. Production already surfaces `manual_review>0` with `due=0` / `email_state=not_required`, so admins never get the list they need to decide unsubscribe vs fix fee data.

## What Changes

- Collect structured **manual-review rows** during the same daily pass (not log-only).
- Email verified funding admins an **Excel-style HTML table** of those rows with the fields needed for manual unsubscribe review: identity, meal-block days, delivery-fee method/package, latest fee payment facts (amount, status, month, date), wallet balance, and a clear **review reason**.
- Keep auto-cancel and unpaid **due** behavior unchanged; either extend the existing admin email with a second section or send a dedicated manual-review message when that list is non-empty (design chooses one idempotent shape).
- Treat empty manual-review list as no extra send; preserve per-target-date idempotency so a completed pass does not re-mail.
- Update backend docs and tests for the new email contract.

## Capabilities

### New Capabilities

- _(none)_

### Modified Capabilities

- `long-meal-block-auto-cancel`: Manual-review customers must be included in the admin email digest with spreadsheet-like columns; due-only email / “nobody due → no email” rules adjust so a non-empty manual-review list still notifies admins without auto-cancelling those subscriptions.

## Impact

- `orders/services/long_meal_block_cancel.py` (row model, HTML/plain formatting, send conditions, run completion / `email_state`)
- Possibly `LongMealBlockCancelRun` if email-state semantics need a clearer “sent for due and/or review” meaning (prefer minimal model change)
- `orders/tests/test_long_meal_block_cancel.py`
- `orders/docs/backend/long-meal-block-auto-cancel.md`
- Recipients remain `resolve_funding_admin_emails()`; cron schedule/wrapper unchanged
- No customer-facing API or auto-unsubscribe rule changes for manual-review cases
