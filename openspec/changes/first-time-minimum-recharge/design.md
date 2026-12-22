# Design

## Context

See `proposal.md` for motivation. Observed production code:

- Regular floor is enforced only in `wallet/services/funding.py` `request_recharge` via `get_order_wallet_settings().minimum_recharge_amount`.
- Subscription Minimum is `OrderWalletSettings.min_wallet_balance_to_order` (Admin Settings label); regular floor is `minimum_recharge_amount`.
- Customer wallet GET exposes thresholds through `WalletSerializer` (`minimum_recharge_amount` today = global regular only).
- Provider recharges are pending until admin `approve_recharge`; reject sets `status=failed` (no separate `rejected` enum).
- Completed recharge history already distinguishes `type=recharge` from referral/refund/adjustment credits.
- Clients: `befood-frontend` `WalletRechargeForm` and `befood_mobile` recharge amount step both hard-fallback to `500` and validate against `wallet.minimum_recharge_amount`.
- Prior change `minimum-recharge-amount` introduced the regular setting; this change layers customer-effective logic on top without new Admin fields.

## Goals / Non-Goals

**Goals:**

- Single centralized resolver for first-time flag + effective minimum used by request validation and wallet serialization.
- History-derived eligibility so legacy customers with completed recharges are never misclassified as first-time.
- Concurrent-safe prevention of multiple below-regular successful uses of the first-time floor.
- Additive API fields; update web + mobile to consume effective amount and show bilingual first-time copy.
- Regression coverage without rewriting balances or non-recharge ledger paths.

**Non-Goals:**

- New Admin Settings fields or changing threshold ordering rules among subscribe/reminder/meal-stop.
- Auto-approving recharges or changing pending → completed credit mechanics.
- Changing referral/cashback/refund credit amounts or eligibility.
- Rewriting historical wallet rows or backfilling a persisted boolean for every customer (compute from history).
- Changing admin funding list/approve UX beyond any error surfaced if a second race-approve is blocked.

## Decisions

### 1. Compute eligibility from completed recharge history (no required DB column)

**Choice:** `is_first_time_recharge = not WalletTransaction.objects.filter(wallet=…, type=recharge, status=completed).exists()`.

**Rationale:** Matches business rule exactly; correctly classifies legacy customers; avoids migration/backfill risk on a live ledger. Expose as API field name `is_first_time_recharge` even though it is computed.

**Alternatives considered:** Persist `Wallet.has_completed_recharge` / `is_first_time_recharge` — faster reads but needs backfill + dual-write; defer unless query cost appears in production.

### 2. Central helper in funding/settings layer

**Choice:** Add a small pure helper (e.g. `resolve_recharge_minimum(wallet) -> (is_first_time, effective_minimum, regular_minimum)`) used by:

1. `request_recharge` validation
2. `WalletSerializer` / recharge response enrichment
3. Tests

**Rationale:** Prevents web vs mobile vs future methods drifting; keeps Decimal logic off serializers.

**Alternatives considered:** Duplicate logic in serializer and view — rejected (multi-client drift).

### 3. Concurrent / duplicate first-time floor protection (defense in depth)

**Choice:**

1. **Request-time (primary):** Under existing `Wallet.select_for_update()`, if `amount < regular_minimum` then require first-time eligibility AND no other live `pending` recharge on that wallet with `amount < regular_minimum`. Failed/cancelled/pending-at-or-above-regular do not block first-time.
2. **Approve-time (secondary):** Before crediting, if the wallet already has another `completed` recharge and this txn’s `amount < current regular_minimum`, reject approve with a clear conflict (rare race if two below-regular pendings existed before deploy). Prefer not silently completing a second below-regular success.

**Rationale:** Honors “pending does not end first-time” while blocking “two concurrent 500 approvals.”

**Alternatives considered:** Allow unlimited below-regular pendings and only check at approve — weaker UX (customer pays twice before one fails). Block any second pending entirely — too strict for legitimate retry after a high-amount pending.

### 4. Keep `minimum_recharge_amount` semantics; add effective fields

**Choice:** Wallet summary keeps `minimum_recharge_amount` = admin regular setting; adds `is_first_time_recharge` + `effective_minimum_recharge_amount`. `RECHARGE_BELOW_MINIMUM` response field `minimum_recharge_amount` reports the **effective** floor applied to that rejection (same pattern as today: the value the client must meet).

**Rationale:** Additive for summary; error payload already means “minimum you needed”; clients must switch validation to `effective_minimum_recharge_amount`.

**Alternatives considered:** Overwrite summary `minimum_recharge_amount` with effective — better for unupdated apps, but changes field meaning for any consumer that expects the admin regular value. Rejected for compatibility clarity.

### 5. Client UX

**Choice:** Web + Flutter read `effective_minimum_recharge_amount` (fallback chain: effective → minimum_recharge → safe parse). Show first-time banner only when `is_first_time_recharge` is true; interpolate amount from API (never hardcode 500/1000 in copy). After approve, refresh wallet so UI flips to regular floor.

**Rationale:** Matches bilingual requirement; survives admin threshold edits.

### 6. No schema migration by default

**Choice:** Ship without Django model migrations unless approve-time/request-time locking proves insufficient and a denormalized flag is approved later.

**Rationale:** Production safety — zero irreversible DB change for this feature.

## Risks / Trade-offs

- **[Risk] Old mobile/web builds still validate against regular `minimum_recharge_amount`** → Mitigation: ship client updates with backend; document that first-time UX requires client release. Backend still accepts first-time amounts even if old UI blocks them until update.
- **[Risk] `exists()` on transactions under load** → Mitigation: query is indexed-friendly (`wallet_id`, `type`, `status`); monitor; optional denormalized flag later.
- **[Risk] Two below-regular pendings created before this deploy** → Mitigation: approve-time secondary check blocks second completion.
- **[Risk] Spec/docs drift with outdated `wallet-funding` “immediate credit” history** → Mitigation: this change only ADDS effective-minimum requirements; does not rewrite legacy funding narrative in the same PR.
- **[Trade-off] Blocking a second below-regular pending** means a customer with one open ৳500 pending must wait for approve/reject before another ৳500 attempt → Acceptable; they may still submit ≥ regular minimum if product wants (optional; default reject only below-regular duplicates).

## Migration Plan

1. Deploy backend (helper + validation + serializer fields + tests). No DB migration.
2. Deploy/update customer web and Flutter that consume new fields.
3. Smoke: new customer ৳500 pending → approve → second request requires regular minimum; returning customer with history never sees first-time.
4. Rollback: revert backend release; behavior returns to single global minimum. Additive response fields are ignored by old clients; no data repair needed.

## Open Questions

None material for implementation. Assumed: admin-rejected recharges remain `status=failed` and do not count as completed; “Rejected” in product language maps to that status.
