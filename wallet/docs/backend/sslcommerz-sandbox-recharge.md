# SSLCOMMERZ sandbox recharge (backend)

A customer recharges the wallet on the SSLCOMMERZ hosted page. No gateway SDK is used: the backend
opens a session over REST, the client opens `gateway_url` in a browser, and the backend confirms
the payment before it credits the wallet. **Sandbox only.** `core/settings/prod.py` forces
`SSLCOMMERZ_ENABLED = False`, because sandbox test cards would credit a wallet for free.

The manual flow (bKash, Nagad, bank with admin approval) is unchanged.

## Flow

1. `POST /wallet/recharge/sslcommerz/sessions/` stores a `GatewayRechargeSession` and opens the
   gateway session. No ledger row and no balance change.
2. The customer pays in the browser.
3. Any of these starts a confirmation:
   - **IPN** `POST /wallet/recharge/sslcommerz/ipn/` (server to server, `verify_sign` checked)
   - **Browser callback** `POST /wallet/recharge/sslcommerz/callback/{success|fail|cancel}/`
   - **Status check** `GET /wallet/recharge/sslcommerz/sessions/{public_id}/`, which queries the
     gateway by `tran_id`, at most every 5 seconds. It works without a public address.
4. The Order Validation API must answer `VALID` or `VALIDATED` for our `tran_id`.
5. `complete_gateway_recharge` creates the ledger row and runs the same completion as an admin
   approval: balance, Admin Wallet custody, invoice, meal resume, fee retry, notification.

## Rules

| Rule | How |
| --- | --- |
| Credit once | Row lock on the session, one-to-one ledger row, key `sslcommerz:{tran_id}` |
| One session per tap | `Idempotency-Key`, unique per wallet; another amount gives 409 |
| Never trust the browser or IPN body | Only the Validation API can lead to a credit |
| Exact amount and currency | Both `amount` and `currency_amount` equal the session amount, in BDT |
| Mismatch or `risk_level` other than 0 | Status `review`, no credit, `failure_reason` says why |
| Paid after cancel, fail or expiry | Credited: the money has arrived |
| Wallet frozen after the session began | Credited, as with an admin approval |
| Minimum amount | The same as for a manual recharge, and at least 10 BDT (gateway limit) |

| Status | Meaning |
| --- | --- |
| `initiated` | Stored, gateway session not open yet |
| `pending` | Payable, or not confirmed yet |
| `completed` | Wallet credited |
| `failed`, `cancelled`, `expired` | Nothing collected |
| `review` | Paid, held for a person to check in Django admin |

Card numbers are never stored, and the store password is never logged. A gateway error is logged
by its type only, because its text can hold the request address with the password.

## Settings (environment)

| Variable | Meaning |
| --- | --- |
| `SSLCOMMERZ_ENABLED` | `true` to switch it on outside production |
| `SSLCOMMERZ_STORE_ID`, `SSLCOMMERZ_STORE_PASS` | Sandbox credentials. Never commit them |
| `SSLCOMMERZ_CALLBACK_BASE_URL` | This backend as the phone's browser reaches it |
| `SSLCOMMERZ_IPN_BASE_URL` | Public HTTPS tunnel for IPN. Optional |

## Verify

```bash
DJANGO_ENV=local python manage.py test wallet.tests.test_sslcommerz_recharge
```

Two concurrency tests need PostgreSQL and are skipped on SQLite.

## Before a live mode

Live host and credentials, an approval step for `review` payments, refunds, a scheduled job that
reconciles open sessions whose customer never came back, and rules on withdrawing card money.
