# Online recharge with SSLCOMMERZ (mobile)

Target client: Flutter mobile app. All calls need `Authorization` and a verified customer.
The client needs no gateway SDK and holds no credential.

## Workflow

1. `GET /wallet/recharge/sslcommerz/` when the recharge screen opens. Show the option only for
   `{"enabled": true}`. Treat 404 or an error as off.
2. `POST /wallet/recharge/sslcommerz/sessions/` with an `Idempotency-Key` header (64 characters at
   most). Repeat the same key when the answer was lost; use a new key for a new payment.
3. Open `gateway_url` in an in-app or external browser.
4. When the app returns to the foreground, call
   `GET /wallet/recharge/sslcommerz/sessions/{public_id}/` until `status` is final.
5. On `completed`, reload the wallet.

Never show success because the browser reached a certain page. Only `status` decides.

## Request and response

```json
{"amount": "500.00"}
```

```json
{
  "public_id": "6f1f7e0e-4a4c-4a57-8a1c-0c7a3a3c4d11",
  "status": "pending",
  "amount": "500.00",
  "currency": "BDT",
  "is_sandbox": true,
  "gateway_url": "https://sandbox.sslcommerz.com/EasyCheckOut/...",
  "transaction_id": "BF0123456789abcdef0123456789ab",
  "failure_reason": "",
  "wallet_transaction_public_id": null,
  "created_at": "2026-12-31T15:00:00+06:00",
  "completed_at": null
}
```

`gateway_url` is null unless `status` is `pending`. `wallet_transaction_public_id` is set when
`status` is `completed`; that ledger row has `method` `sslcommerz`.

| `status` | Show |
| --- | --- |
| `initiated`, `pending`, unknown value | Not confirmed yet, allow another check |
| `completed` | Success |
| `failed`, `cancelled`, `expired` | Not charged, allow a new payment |
| `review` | Received and being checked. Do not offer to pay again |

## Errors

| HTTP | `code` | Meaning |
| --- | --- | --- |
| 400 | `RECHARGE_BELOW_MINIMUM` | See `minimum_recharge_amount` |
| 400 | none | Invalid amount or frozen wallet |
| 403 | `ONLINE_RECHARGE_DISABLED` | Switched off |
| 403 | none | Customer not verified |
| 404 | none | No such session for this customer |
| 409 | `BELOW_REGULAR_RECHARGE_PENDING` or none | Pending small recharge, or key reused with another amount |
| 502 | `GATEWAY_UNAVAILABLE` | Try again with a new key |
