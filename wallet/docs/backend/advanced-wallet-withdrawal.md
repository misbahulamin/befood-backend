# Advanced Wallet Withdrawal Management

## Quick summary

Customers request withdrawals to **bKash**, **Nagad**, or **Bank** with validated account details. The system reserves the **gross** amount from recharge balance, stores charge/net snapshots, and on admin approve debits Admin Wallet custody by **net payout** only.

| Endpoint | Method | Who | Purpose |
|----------|--------|-----|---------|
| `/wallet/withdrawal-methods/` | GET | Customer | Enabled methods + required fields |
| `/wallet/withdraw/preview/` | POST | Customer | Charge/net preview |
| `/wallet/withdraw/` | POST | Customer | Create pending withdraw (breaking: method + account required) |
| `/wallet/transactions/` | GET | Customer | History includes masked `withdraw` block |
| `/api/v1/web/wallet-funding/withdrawal-settings/` | GET/PATCH | Admin | Configure methods/fees |
| `/api/v1/web/wallet-funding/requests/` | GET | Admin | Review queue with charge/net/account |
| `.../requests/{public_id}/approve/` | POST | Admin | Approve; optional `external_ref`, `admin_note`; custody = net |
| `.../requests/{public_id}/reject/` | POST | Admin | Reject; releases **gross** |

## Accounting

```text
Create:  customer recharge -= gross; pending; store charge + net + snapshot
Approve: completed; Admin Wallet customer_withdraw debit = net; no second customer debit
Reject:  customer recharge += gross; failed; no Admin Wallet debit
```

- Charge is retained on the customer transaction; it is **not** posted as Admin Wallet expense/profit automatically.
- Legacy rows with null charge/net: treat charge as `0.00` and net as gross.

## Charge formula (Decimal, 2 dp)

```text
percent_base = max(gross - percent_base_adjustment, 0)
charge = fixed_fee + (percent_base * percent_fee / 100)
net = gross - charge
```

Reject when `net <= 0` or charge ≥ gross. No formula eval.

## Withdrawable

- Active subscription: `max(0, recharge - meal_stop_threshold)`
- Otherwise: `max(0, recharge - finalized_meal_liability)`
- Commission is never withdrawable.

## Permissions

- Customer endpoints: verified wallet customer (phone/email/social identity).
- Admin endpoints: verified admin.

## How to verify

```bash
python manage.py migrate wallet
python manage.py test wallet.tests.test_withdrawal_advanced wallet.tests.test_manual_funding wallet.tests.test_withdraw_resolution_notifications
```
