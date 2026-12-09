# Admin Frontend — Withdrawal Configuration & Review

Target client: **web admin** (`befood-frontend`).

## Endpoints

### Withdrawal settings

- `GET /api/v1/web/wallet-funding/withdrawal-settings/`
- `PATCH /api/v1/web/wallet-funding/withdrawal-settings/`

Auth: verified admin token.

**GET response (array):**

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
    "routing_number_required": false,
    "created_at": "...",
    "updated_at": "..."
  }
]
```

**PATCH body:**

```json
{
  "methods": [
    {
      "method": "bkash",
      "is_enabled": true,
      "display_name": "bKash",
      "fixed_fee": "5.00",
      "percent_fee": "2.0000",
      "percent_base_adjustment": "5.00",
      "min_amount": "100.00",
      "max_amount": null,
      "routing_number_required": false
    }
  ]
}
```

Do **not** send `formula` / expression fields — API rejects them.

### Funding review (withdraw)

- List/detail: existing `/api/v1/web/wallet-funding/requests/?type=withdraw`
- New fields: `withdrawal_charge`, `net_payout_amount`, `payout_account` (full), `charge_config_snapshot`, `has_active_subscription`, wallet balances, `admin_note`, `external_ref`

**Approve body (optional):**

```json
{
  "external_ref": "BKASH-TX-123",
  "admin_note": "Paid from ops float"
}
```

**Reject body:** `{ "reason": "..." }` (unchanged). Float shortfall on approve → `409`, request stays pending.

## Admin UI checklist

- [ ] Settings → Withdrawal Configuration page listing bkash/nagad/bank
- [ ] Toggles: enable, display name, fixed fee, % fee, base adjustment, min/max, bank routing required
- [ ] Save via PATCH; show field errors; reject formula UI
- [ ] Withdraw review table columns: customer, subscription flag, gross, charge, net, method, masked/full account (admin sees full)
- [ ] Detail shows charge snapshot (read-only)
- [ ] Approve form: external ref + admin note; show net amount to transfer
- [ ] Reject form: reason; confirm gross release messaging
- [ ] Handle 409 float shortfall without clearing the pending row

Maps 1:1 to `withdrawal-settings` and funding `requests` approve/reject contracts above.
