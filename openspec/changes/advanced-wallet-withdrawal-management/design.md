# Design

## Context

See `proposal.md` for motivation. Current runtime already uses **pending withdraw + recharge reservation** via `wallet/services/funding.py` (`request_withdraw` / `approve_withdraw` / `reject_withdraw`), not the stale main-spec “immediate completed manual withdraw” path. Withdrawable math in `wallet/services/withdrawable.py` already branches active subscription vs finalized meal liability; commission is recharge-only excluded. Gaps are payout destination, configurable fees, snapshots, admin/mobile UX contracts, notification copy, and aligning custody/reporting to gross vs net.

Sibling repos (`befood-frontend`, `befood_mobile`) are out of this OpenSpec edit root; this design produces backend APIs + frontend docs that those repos implement.

## Goals / Non-Goals

**Goals:**

- Extend the existing `WalletTransaction(type=withdraw)` funding workflow instead of inventing a parallel withdraw stack.
- Store payout method, account details, charge, net payout, and immutable config snapshots on each request.
- Centralize fee math in one Decimal service used by preview and create.
- Keep reserve-on-request / release-on-reject / custody-on-approve; customer debit = gross; Admin Wallet custody debit = net payout.
- Ship admin + mobile contracts as `wallet/docs/frontend/*` without requiring automated payout rails.

**Non-Goals:**

- Live bKash/Nagad/Bank transfer API integration.
- Making referral commission cash-withdrawable.
- Changing meal-stop cron / meal charging / recharge provider uniqueness rules except where withdraw method reuse touches shared enums.
- Treating customer withdrawal charge as automatic verified profit or provider expense.

## Decisions

### 1. Keep `WalletTransaction` as the withdraw request entity

**Choice:** Extend `WalletTransaction` (+ structured metadata / related payout detail fields) rather than add a separate `WithdrawalRequest` model as the primary resource.

**Why:** Admin funding review, idempotency, dual-bucket ledger, notifications, and custody already key off wallet transactions (`public_id` routes under `/api/v1/web/wallet-funding/`).

**Alternatives considered:** New `WithdrawalRequest` FK’d to wallet txn — clearer domain name, but duplicates lifecycle and risks double-writes. Rejected for this change; can extract later if needed.

**Storage shape:** Prefer additive typed fields where queried/filtered (method already exists; add `withdrawal_charge`, `net_payout_amount`, optional JSON `payout_account`, `charge_config_snapshot`). Sensitive account JSON stored server-side; customer serializers mask.

### 2. Withdrawal method config as a dedicated settings model

**Choice:** New singleton/collection config for withdrawal methods (e.g. `WithdrawalMethodSettings` rows keyed by `bkash|nagad|bank`) rather than overloading `OrderWalletSettings`.

**Why:** Order-wallet settings already own subscription/meal thresholds with cross-field ordering constraints. Withdrawal fees are per-method and orthogonal.

**Alternatives considered:** Stuffing fee fields into `OrderWalletSettings` — simpler migration, worse cohesion. Rejected.

### 3. Safe fee engine (no formula eval)

**Choice:** Explicit parameters: `fixed_fee`, `percent_fee`, `percent_base_adjustment`, optional `min_amount` / `max_amount`, `is_enabled`, `display_name`.

**Computation (Decimal, quantize 0.01):**

```text
percent_base = max(gross - base_adjustment, 0)
charge = fixed_fee + (percent_base * percent_fee / 100)
net = gross - charge
```

Reject when `net <= 0` or charge ≥ gross. No `eval`, no expression DSL.

### 4. API surface: extend existing routes + additive helpers

| Concern | Approach |
|---------|----------|
| Withdrawable | Already on `GET /wallet/` — ensure subscription-aware docs/OpenAPI match code |
| Methods | `GET /wallet/withdrawal-methods/` (or under withdraw nested resource) |
| Preview | `POST /wallet/withdraw/preview/` |
| Create | Extend `POST /wallet/withdraw/` (**breaking** body) |
| History | Extend existing transaction serializers |
| Admin config | `GET/PATCH /api/v1/web/wallet/withdrawal-settings/` (or equivalent web route) |
| Admin review | Extend `/api/v1/web/wallet-funding/` list/detail/approve/reject |

Do not create a second customer withdraw collection.

### 5. Accounting: gross reserve, net custody

```text
Create:  customer recharge -= gross; status=pending; store charge+net+snapshot
Approve: status=completed; Admin Wallet customer_withdraw debit = net; no second customer debit
Reject:  customer recharge += gross; status=failed; no Admin Wallet debit
```

**Why net custody:** Cash leaving the platform equals what admin actually transfers. Charge remains BeFood-retained margin pending separate profit verification; must not post as `EXPENSE_TYPES` or inflate `total_expenses`.

**Legacy rows:** Pre-change withdraws lack charge/net — treat missing charge as `0.00` and net = gross for custody/display backward compatibility.

### 6. Idempotency fingerprint includes payout identity

Extend withdraw idempotency fingerprint to cover amount + method + normalized account fingerprint (not only amount), matching recharge’s payload-sensitive conflict behavior.

### 7. Notifications

Update `funding_customer_notifications` templates to banking-style EN/BN bodies including gross, net, and available balance; keep existing `type` keys (`wallet_withdraw_approved` / `wallet_withdraw_rejected`) unless a documented additive alias is required for mobile routing.

### 8. Cross-repo delivery

Backend change owns models, APIs, tests, OpenAPI, and frontend docs. Admin/mobile UI tasks in `tasks.md` are contract-driven checklist items; implementation edits in sibling repos happen outside this OpenSpec apply root unless the operator expands scope.

## Risks / Trade-offs

- **[BREAKING withdraw body]** → Mobile/web must ship with backend; document migration and reject amount-only payloads clearly (`422`).
- **[Custody amount change for fees]** → Historical approve path debited gross; new path debits net. Mitigate with migration notes, report field clarity, and tests for both legacy (charge=0) and fee cases.
- **[Sensitive account storage]** → Encrypt-at-rest if project already has a pattern; otherwise restrict admin-only full disclosure, mask in customer APIs, scrub logs.
- **[Concurrent duplicate withdraws]** → Keep `select_for_update` on wallet + idempotency; pending reservation already reduces withdrawable.
- **[Spec drift vs main `wallet-funding`]** → This change’s MODIFIED requirements realign main specs to pending+reserve reality at archive time.

## Migration Plan

1. Add withdrawal method settings + withdraw monetary/snapshot fields via Django migrations; seed default methods (enabled, zero fees) so behavior stays fee-neutral until admin configures.
2. Deploy backend behind coordinated app release; old mobile amount-only clients will fail validation until updated.
3. Backfill display defaults for historical withdraws: `withdrawal_charge=0`, `net_payout=amount`, `method` may remain `manual`.
4. Rollback: feature-flag new validation only if needed; monetary fields are additive and safe to leave populated.

## Open Questions

- Whether routing number is required for all bank withdrawals by default, or optional until ops requests it (default assumption: **optional** unless settings mark required).
- Whether Admin Wallet should later gain an explicit “withdrawal fee income” ledger type; deferred — charge is stored on the customer txn without auto profit recognition in this change.
