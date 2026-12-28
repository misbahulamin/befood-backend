# Customer Wallet — Frontend Integration

## Summary

Authenticated **identity-verified** customers can view their wallet balance, browse ledger history, and submit manual recharge / withdraw requests. Identity means **phone verified OR email verified OR linked Google/Facebook** — phone-registered users do **not** need email verification to use wallet APIs. Live bKash/Nagad gateways are **not** integrated yet; customer funding is admin-reviewed (pending until approve).

**Base path:** `/wallet/`  
**Auth:** `Authorization: Token <token>`  
**Permission:** `IsVerifiedWalletCustomer` (`CUSTOMER` group + unified identity verification)  
**Identity:** use `public_id` (UUID) only — never integer database IDs

---

## Endpoint grid

| Method | Path | Why |
|--------|------|-----|
| `GET` | `/wallet/` | Show balance / status; creates wallet on first call |
| `GET` | `/wallet/transactions/` | Paginated history (newest first) |
| `GET` | `/wallet/transactions/{public_id}/` | Single transaction detail |
| `POST` | `/wallet/recharge/` | Submit pending recharge (amount + method + transaction id) |
| `POST` | `/wallet/withdraw/` | Submit pending withdraw (reserves recharge balance) |

---

## Recommended UI flow

1. After login, call `GET /wallet/` to render balance.
2. Optionally load `GET /wallet/transactions/?page=1` for history.
3. Recharge screen → `POST /wallet/recharge/` with amount, `payment_method`, and `transaction_id`.
4. Withdraw screen → `POST /wallet/withdraw/` with amount (ensure UI checks `withdrawable_balance` first; server still enforces).
5. On flaky networks, send `Idempotency-Key` (UUID) so retries do not double-apply.

---

## Money format

- Amounts are decimal strings with **at most 2 decimal places** (e.g. `"500.00"`).
- Currency is currently always `BDT`.
- Min amount: `0.01`. Max amount: `100000.00`.
- Do **not** use floating-point math for display totals; treat API strings as source of truth.

---

## UUID rules

- Wallet and transactions expose `public_id` only.
- Transaction detail URLs use `public_id`, not numeric `id`.
- Looking up another customer’s transaction `public_id` returns `404` (not `403`).

---

## Auth headers

```http
Authorization: Token <your_token>
Content-Type: application/json
Idempotency-Key: <optional-uuid-for-funding>
```

Optional: body field `idempotency_key` is accepted if the header is omitted. Header wins when both are present.

---

## Identity verification (phone vs email)

| Customer type | Wallet access |
|---------------|---------------|
| Phone OTP registered (`phone_verified=true`) | Allowed — email optional |
| Email verified | Allowed |
| Google / Facebook linked | Allowed |
| None of the above | `403` — see message below |

Do **not** hard-block recharge UI solely because email is missing when `verification_status.identity_verified` or `phone_verified` is true.

### Identity `403` (English API)

```text
Identity verification is required before accessing your wallet.
```

**Recommended Bangla UI (mobile):** e.g. `ওয়ালেট ব্যবহার করতে আগে পরিচয় যাচাই করুন (ফোন OTP)।` — do **not** tell phone users to verify email.

See also: `wallet/docs/frontend/phone-verified-wallet-mobile-impact.md`.

---

## Examples

### GET wallet (first access creates zero balance)

```http
GET /wallet/
Authorization: Token ...
```

```json
{
  "public_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "balance": "0.00",
  "currency": "BDT",
  "status": "active",
  "min_wallet_balance_to_order": "500.00",
  "minimum_recharge_amount": "1000.00",
  "is_first_time_recharge": true,
  "effective_minimum_recharge_amount": "500.00",
  "created_at": "2026-07-27T10:00:00.000000+06:00",
  "updated_at": "2026-07-27T10:00:00.000000+06:00"
}
```

`min_wallet_balance_to_order` is the admin-configured floor required before placing a meal package order (eligibility only — order create does not debit the wallet). See [`orders/docs/frontend/order-eligibility-wallet-min-balance.md`](../../orders/docs/frontend/order-eligibility-wallet-min-balance.md).

**First-time recharge fields (additive):**

| Field | Meaning |
|-------|---------|
| `minimum_recharge_amount` | Admin **regular** Minimum Recharge Amount |
| `is_first_time_recharge` | `true` when the wallet has no completed `type=recharge` |
| `effective_minimum_recharge_amount` | Floor clients must validate against (Subscription Minimum when first-time, else regular) |

Validate recharge UI against `effective_minimum_recharge_amount` (fallback: `minimum_recharge_amount`). Show first-time bilingual copy only when `is_first_time_recharge` is true. See [`first-time-minimum-recharge.md`](./first-time-minimum-recharge.md).

### POST recharge

```http
POST /wallet/recharge/
Authorization: Token ...
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000
Content-Type: application/json

{
  "amount": "500.00",
  "note": "Cash top-up"
}
```

```json
{
  "wallet": {
    "public_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "balance": "500.00",
    "currency": "BDT",
    "status": "active",
    "created_at": "...",
    "updated_at": "..."
  },
  "transaction": {
    "public_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    "type": "recharge",
    "direction": "credit",
    "amount": "500.00",
    "balance_after": "500.00",
    "status": "completed",
    "method": "manual",
    "note": "Cash top-up",
    "meal_payment": null,
    "created_at": "...",
    "updated_at": "..."
  }
}
```

### POST withdraw

```http
POST /wallet/withdraw/
Authorization: Token ...
Content-Type: application/json

{
  "amount": "100.00"
}
```

Successful response mirrors recharge shape with `type=withdraw`, `direction=debit`, decreased `balance`, and `meal_payment: null`.

### List transactions

```http
GET /wallet/transactions/?page=1&page_size=20
```

Paginated (`count`, `next`, `previous`, `results`). Default page size 20, max 50.

Meal-delivery charges appear as `type=payment`, `direction=debit`, with a structured `meal_payment` object:

```json
{
  "type": "payment",
  "direction": "debit",
  "amount": "62.00",
  "note": "Meal payment: Premium Meal Package lunch on 2026-08-05",
  "meal_payment": {
    "meal_name": "Premium Meal Package",
    "service_date": "2026-08-05",
    "meal_period": "lunch",
    "order_public_id": "...",
    "delivery_public_id": "...",
    "final_meal_price": "62.00",
    "charge_source": "slot_final_price"
  }
}
```

Charge `amount` is the **published lunch/dinner slot final price** for that delivery (may differ lunch vs dinner). Do not assume it equals package average `per_meal_price_snapshot`. See [`orders/docs/frontend/meal-delivery-wallet-payment.md`](../../orders/docs/frontend/meal-delivery-wallet-payment.md).

Delivery-fee deductions appear as `type=delivery_fee_payment` with a `delivery_fee` block (not `meal_payment`):

```json
{
  "type": "delivery_fee_payment",
  "direction": "debit",
  "amount": "300.00",
  "note": "September 2026 Delivery Fee",
  "meal_payment": null,
  "delivery_fee": {
    "payment_month": 9,
    "payment_year": 2026,
    "period_label": "September 2026",
    "amount": "300.00",
    "processed_by_admin": "Admin Shohan",
    "reason": "September Delivery Fee"
  }
}
```

Admin deduct docs: [`wallet/docs/frontend/delivery-fee-deduction.md`](./delivery-fee-deduction.md).

---

## Field meanings (funding request)

| Field | Required | Meaning |
|-------|----------|---------|
| `amount` | yes | Positive decimal ≤ 2 dp, ≤ 100000.00 |
| `note` | no | Short operator/customer note |
| `idempotency_key` | no | Same as header; unique per wallet |

Clients **must not** send `method` (bKash/Nagad). Server sets `manual`.

---

## Errors (UI hints)

| Status | When | UI suggestion |
|--------|------|----------------|
| `401` | Missing/invalid token | Send to login |
| `400` | Invalid amount, frozen wallet, insufficient funds | Show `detail` / field errors |
| `403` | Not verified customer, or manual funding disabled | Block action / show support message |
| `404` | Unknown or foreign transaction `public_id` | Treat as missing |
| `409` | Same idempotency key, different amount | Generate a new key |

---

## Manual vs future bKash / Nagad

| Today | Later |
|-------|-------|
| `method=manual`, `status=completed` immediately | Customer may start a gateway session → `pending` → webhook completes |
| No provider credentials required | `payments` webhooks will call wallet ledger helpers |
| Withdraw reduces ledger only (no cash rail) | Real payout rail will attach later |

Do not hard-code UI copy that says “paid via bKash” for these endpoints until gateway APIs ship.

---

## Target clients

Mobile and web customer apps.
