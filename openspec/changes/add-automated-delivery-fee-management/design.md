# Design

## Context

See `proposal.md` for motivation. Observed baseline:

- Manual monthly fee debit already exists via `wallet.services.delivery_fee.charge_delivery_fee` + `DeliveryFeePayment` (`paid`/`reversed`, `source` manual|automatic placeholder).
- Quote calculator in `wallet.services.subscription_delivery_fee` uses **hardcoded** lunch/dinner 200 and Both tiers by **subscription quantity**, not sub-location subscriber count.
- Meal charges go through `orders.services.meal_payment.charge_delivered_meal` with no fee line item.
- Settings pattern: singleton `pk=1` models (e.g. `OrderWalletSettings`, `SupportAutoReplySettings`).
- Scheduling: managed shell cron + Django management commands (no Celery worker fleet).
- Admin FE already has Delivery Fees hub + Customer Delivery Fee panel; Settings page has no fee config section.
- Mobile subscribe confirm already quotes monthly fee but has no dual-method selection.

Cross-repo planning home is `befood-backend`; frontend and mobile work is specified here and implemented in sibling repos.

## Goals / Non-Goals

**Goals:**

- Extend existing wallet fee ledger into a dual-method, admin-configured, automated billing system.
- Replace hardcoded Both pricing with admin tiers keyed by sub-location active-subscriber count.
- Keep meal charge-on-deliver, meal-off, wallet min-balance/meal-stop, and manual override working through one billing service.
- Batch background billing with DB uniqueness + locks so duplicate cron/recharge retries cannot double-debit.

**Non-Goals:**

- New Celery/RQ infrastructure.
- Replacing Zone→Location→Sub-location hierarchy or legacy `delivery.DeliveryFeeRule` (per-km) integration.
- Auto-assigning fee methods to legacy subscriptions.
- Household fee sharing or zone-level custom fee overrides beyond subscriber-count tiers.
- Removing admin manual deduction (retain as override through the same service).

## Decisions

### 1. Singleton settings + related tiers table

**Choice:** `DeliveryFeeSettings` singleton (`pk=1`, `load()`/`get_or_create`) for method flags, amounts, billing window, min balance, retry delay minutes, timezone, automation enabled. Separate `DeliveryFeePricingTier` rows (`min_subscribers`, `max_subscribers` nullable for open-ended, `amount`, `is_active`, `sort_order`) for Both monthly tiers.

**Why:** Matches existing admin settings architecture; tiers need CRUD without JSON-blob validation pain.

**Alternatives:** JSON field on settings only — rejected (harder overlap validation and admin UX). New microservice — rejected.

### 2. Persist fee method on subscription, not only on customer

**Choice:** Add `delivery_fee_method` (`per_meal`|`monthly`|blank) and snapshot fields (amounts/rule codes at subscribe time) on `CustomerSubscription`. Blank means legacy / unset → never auto-bill.

**Why:** Method is a subscription commercial term; customers can change plan; blank is the safe migration sentinel.

**Alternatives:** Customer-level only — rejected (ambiguous across cancel/resubscribe). Infer from history — rejected (unsafe).

### 3. Extend `DeliveryFeePayment` status machine instead of a second ledger

**Choice:** Expand statuses to `pending`, `processing`, `paid`, `failed`, `skipped`, `requires_review`, `reversed`. Keep unique constraint for successful paid month (customer + year + month while paid). Pending rows are upserted by billing key; paid transition is transactional with wallet debit.

**Why:** Schema already has `source=automatic` and reporting; one ledger keeps admin history/reporting intact.

**Alternatives:** Separate `MonthlyDeliveryFeeBill` table — possible later if statuses grow; start by extending current model to avoid dual sources of truth.

### 4. Both pricing uses active subscriber count, not quantity

**Choice:** Pricing engine counts distinct customers with active eligible subscriptions assigned to the same `delivery_sub_location` for the billing month (lunch+dinner on one customer = 1). `quantity` remains meal serving count only and no longer drives fee tiers.

**Why:** Matches product requirement; current quantity-based calculator becomes obsolete for monthly Both.

**Migration note:** Quote API and any FE/mobile copy that explain “quantity bands” must switch to subscriber-count messaging. Document as **BREAKING** pricing behavior for Both.

### 5. Per-meal fee as second ledger debit beside meal payment

**Choice:** After successful meal debit (or in the same atomic block after meal amount resolved), if method=`per_meal`, call wallet debit with `type=delivery_fee_payment` (or a dedicated subtype/metadata `purpose=per_meal_delivery_fee`) keyed by delivery public id for idempotency. Meal transaction amount remains slot final price only.

**Why:** Preserves existing meal-payment amount invariants and reporting; clearer wallet history than a combined opaque amount.

**Alternatives:** Inflate meal payment amount — rejected (breaks meal revenue analytics and history clarity).

### 6. Shared billing service for auto + manual

**Choice:** Refactor `charge_delivery_fee` into eligibility → price → lock → debit → record pipeline used by cron, recharge retry, and admin override. Admin may supply amount only when override policy allows; default auto path uses engine amount.

**Why:** Duplicate protection and residual-balance rules must be identical for all entry points.

### 7. Next-meal reserve check

**Choice:** Resolve the customer’s next eligible scheduled `OrderDelivery` (not skipped/missed) and its published slot final price via existing meal pricing helpers. Require `balance - fee_amount >= next_meal_price` (and `balance >= settings.min_wallet_balance`) before debit.

**Why:** Product-critical; avoids stranding customers below the next meal charge.

### 8. Retry via delayed management-friendly hook, not new broker

**Choice:** On recharge approval success path, schedule a deferred retry: prefer existing async-on-commit patterns if present; otherwise write `next_retry_at` on the pending billing row and let the thrice-daily cron pick it up after `retry_delay_minutes` (default 10). Document that exact “10 minutes after recharge” is best-effort within cron granularity unless a short-lived delayed task helper already exists in-repo.

**Assumption:** If no durable delayed-task helper exists, cron + `next_retry_at` is the production mechanism; recharge handler only marks pending rows eligible immediately (`next_retry_at=now+delay`) without blocking the HTTP request on billing.

### 9. Cron batching

**Choice:** Management command `process_monthly_delivery_fee_billing` processes pending/eligible IDs in pages (e.g. 100), `select_for_update(skip_locked=True)` per billing row, skips outside window when creating new month pendings, still retries overdue pendings per policy. Installer adds three UTC runs/day.

### 10. Frontend/mobile contract ownership

**Choice:** Backend ships OpenAPI + `wallet/docs` + `orders/docs` contracts; Admin Settings section and Mobile method cards consume estimate/config endpoints only (no hardcoded fees). Sibling-repo PRs track the same OpenSpec change name in commit/PR body.

## Risks / Trade-offs

- **[Double charge]** → Unique paid constraint + processing lock + idempotency keys on wallet metadata.
- **[Both pricing surprise vs old quantity quotes]** → Explicit API field changes, mobile notice, admin announcement; no silent dual formula.
- **[Legacy blank method]** → Auto-skip + `requires_review` queue for ops; admin assignment UI required before charge.
- **[Cron delay vs “10 min after recharge”]** → `next_retry_at` + frequent billing cron; accept up to ~few hours worst-case if only thrice daily unless a tighter schedule is added later.
- **[Subscriber count hot-path load]** → Cache count per sub-location per billing job run; avoid N+1 inside batch.
- **[Meal-stop interaction]** → Run existing post-debit meal-stop evaluation after monthly/per-meal fee debits consistent with meal charges.
- **[OpenSpec allowedEditRoots is backend-only]** → FE/mobile tasks are contractual; implementation happens in sibling checkouts during apply.

## Migration Plan

1. Ship settings + tiers migrations with seed defaults matching today’s amounts (lunch/dinner 200; Both tiers seeded to 1–2/400, 3–4/350, 5+/300 — **subscriber** ranges, not quantity).
2. Add nullable `delivery_fee_method` on subscriptions; leave existing rows blank.
3. Expand `DeliveryFeePayment` statuses; backfill existing `paid`/`reversed` unchanged.
4. Deploy billing command disabled (`automation_enabled=false`) until admin enables after FE ships.
5. Enable automation in a billing window after smoke tests; keep manual override.
6. Rollback: disable automation flag; fee methods remain stored; meal path feature-flag via method presence / settings disable for per-meal.

## Open Questions

- Exact admin UX for assigning a fee method to legacy blank subscriptions (customer self-serve vs admin-only) — default to admin-required assignment before first auto bill; customer can set on next subscribe/modify if product allows.
- Whether per-meal fee uses the same `delivery_fee_payment` wallet type with metadata discrimination vs a new enum value — prefer metadata + clear serializer discrimination first to minimize ledger churn; add enum only if reporting requires it.
