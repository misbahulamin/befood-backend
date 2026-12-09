# Wallet withdraw approve / reject — customer push

After an admin **approves** or **rejects** a pending customer withdrawal, the backend finalizes the ledger (existing behavior) and then, **after commit**, sends a best-effort customer FCM push and matching inbox row.

Admin pending-submit emails and custody / reservation rules are unchanged.

## Flow

```text
POST .../wallet-funding/requests/{public_id}/approve/   (withdraw)
  → approve_withdraw (atomic)
       status → completed
       sync Admin Wallet custody
  → transaction.on_commit
       notify_customer_withdraw_approved(txn_id)

POST .../wallet-funding/requests/{public_id}/reject/    (withdraw)
  → reject_withdraw (atomic)
       release reservation credit
       status → failed
  → transaction.on_commit
       notify_customer_withdraw_rejected(txn_id)
```

HTTP approve/reject success does **not** depend on FCM.

## Push contract (FCM) — approved

| Key | Example |
|-----|---------|
| `type` | `wallet_withdraw_approved` |
| `screen` | `wallet` |
| `entity_type` | `wallet_transaction` |
| `entity_id` | transaction `public_id` |
| `amount` | `"100.00"` |
| `balance` | `"400.00"` (available after reservation / commit) |
| `approved_at` | ISO local timestamp |

Title: `Wallet Debited Successfully`  
Body (EN + BN companion):

```text
BDT 100.00 has been debited from your BeFood account. Available Balance: BDT 400.00.

BDT 100.00 আপনার BeFood অ্যাকাউন্ট থেকে কেটে নেওয়া হয়েছে। উপলব্ধ ব্যালেন্স: BDT 400.00।
```

## Push contract (FCM) — rejected

| Key | Example |
|-----|---------|
| `type` | `wallet_withdraw_rejected` |
| `screen` | `wallet` |
| `entity_type` | `wallet_transaction` |
| `entity_id` | transaction `public_id` |
| `amount` | `"80.00"` |
| `rejection_reason` | `"docs incomplete"` (may be empty) |
| `rejected_at` | ISO local timestamp |

Title: `Withdrawal Request Rejected`  
Body states the request of `BDT {amount}` was rejected and that **no amount has been deducted**. When `rejection_reason` is non-empty it is appended. Bengali companion text is included; copy must never imply a successful debit.

## Send safety

- Schedule only on real `pending → completed|failed` inside `approve_withdraw` / `reject_withdraw`.
- Second approve/reject → `FundingRequestConflictError`; no second customer notice.
- Amount/balance from committed `txn` / wallet values after resolution.
- FCM / inbox failure → logged; ledger stays committed.

## Code map

| Module | Role |
|--------|------|
| `wallet/services/funding.py` | `approve_withdraw` / `reject_withdraw` + `_schedule_customer_withdraw_resolved_notification` |
| `wallet/services/funding_customer_notifications.py` | `notify_customer_withdraw_approved` / `notify_customer_withdraw_rejected` |

## How to verify

```bash
python manage.py test wallet.tests.test_withdraw_resolution_notifications
```
