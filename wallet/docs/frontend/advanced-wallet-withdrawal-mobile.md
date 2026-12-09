# Mobile Frontend — Withdraw Redesign

Target client: **mobile** (`befood_mobile`).

## Breaking change

`POST /wallet/withdraw/` no longer accepts amount-only payloads. Clients must send `method` + `payout_account`.

## Flow

1. `GET /wallet/` — show `balance`, `recharge_balance`, `commission_balance`, `withdrawable_balance`, `meal_stop_threshold`
2. `GET /wallet/withdrawal-methods/` — render method cards from enabled methods + `required_fields`
3. Collect dynamic fields; for bkash/nagad require confirm match client-side (server also validates)
4. `POST /wallet/withdraw/preview/` with `{ "amount", "method" }` — display charge + net (informational)
5. `POST /wallet/withdraw/` with amount, method, payout_account (+ optional Idempotency-Key)
6. History: `GET /wallet/transactions/` — use `withdraw` block + `customer_status`

## Examples

**Methods**

```http
GET /wallet/withdrawal-methods/
```

```json
[
  {
    "method": "bkash",
    "display_name": "bKash",
    "is_enabled": true,
    "fixed_fee": "0.00",
    "percent_fee": "0.0000",
    "percent_base_adjustment": "0.00",
    "min_amount": null,
    "max_amount": null,
    "required_fields": [
      {"name": "account_number", "label": "Account number", "input_type": "tel", "required": true},
      {"name": "confirm_account_number", "label": "Confirm account number", "input_type": "tel", "required": true}
    ]
  }
]
```

**Preview**

```json
POST /wallet/withdraw/preview/
{ "amount": "400.00", "method": "bank" }

→ { "method": "bank", "amount": "400.00", "withdrawal_charge": "10.00", "net_payout_amount": "390.00", "currency": "BDT" }
```

**Create**

```json
POST /wallet/withdraw/
{
  "amount": "400.00",
  "method": "bkash",
  "payout_account": {
    "account_number": "01712345678",
    "confirm_account_number": "01712345678"
  }
}
```

Bank create requires `bank_name`, `account_number`, `account_holder_name`, `branch_name`, and `routing_number` when settings mark it required.

**History withdraw block**

```json
{
  "type": "withdraw",
  "status": "completed",
  "customer_status": "Successful",
  "amount": "400.00",
  "withdraw": {
    "method": "bkash",
    "payout_account": { "masked_account_number": "*******5678" },
    "withdrawal_charge": "7.90",
    "net_payout_amount": "392.10",
    "external_ref": null,
    "customer_status": "Successful"
  }
}
```

Never display full account numbers from customer APIs. Status map: pending→Pending, completed→Successful, failed→Failed.

## Mobile UI checklist

- [ ] Balances strip: total / recharge / commission / withdrawable
- [ ] Method cards from GET methods only
- [ ] Dynamic fields from `required_fields`
- [ ] Preview-driven charge/net (do not invent local fee math as authority)
- [ ] Create requires method + account; amount-only blocked
- [ ] Idempotency-Key header on create
- [ ] History masking + customer_status mapping
- [ ] Push types unchanged: `wallet_withdraw_approved` / `wallet_withdraw_rejected` (copy now includes gross/net/balance)

Maps 1:1 to documented customer endpoints/fields above.
