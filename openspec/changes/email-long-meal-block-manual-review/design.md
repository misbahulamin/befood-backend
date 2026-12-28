# Design

## Context

See `proposal.md` for motivation. The daily pass in `orders/services/long_meal_block_cancel.py` already classifies eligible subscribers into cancel / due / manual_review. Due rows become one branded HTML email via `resolve_funding_admin_emails()`. Manual review only increments a counter and writes warning logs (`reason=…`), so ops cannot act from inbox when `due=0` and `manual_review>0`. Cron wrapper and dinner-off gate stay unchanged.

## Goals / Non-Goals

**Goals:**

- Build structured manual-review rows during `_evaluate_and_act` with a stable reason code plus fee/block fields admins need to unsubscribe or fix data.
- Send one idempotent admin digest per target date when due and/or review lists are non-empty, with spreadsheet-like HTML tables (and plain-text mirrors).
- Keep fee-matrix cancel/hold rules identical; only notification coverage expands.

**Non-Goals:**

- Auto-cancelling manual-review customers.
- New admin API / UI for the list.
- Changing eligibility, schedule gate, or managed cron installer.
- Attaching a real `.xlsx` file (HTML table is enough; clients can copy into sheets).

## Decisions

### 1. One combined digest (due + review sections)

**Choice:** Extend `send_due_admin_email` into a single “long meal-block digest” that optionally renders a Due table and a Manual review table in one `EmailMultiAlternatives` message.

**Why:** Matches “excel-like rows/columns in the mail already used for due”; avoids two messages and two idempotency tracks for the same pass.

**Alternatives:** Separate review-only email → more subject noise and duplicated recipient/idempotency logic.

### 2. Structured `ManualReviewRow` + reason codes

**Choice:** Add a dataclass parallel to `DueCustomerRow` with fields: `customer_id`, name, mobile, `block_days`, method, package, `is_free_delivery` (nullable/`unknown`), latest payment amount/status/month/date (nullable), wallet balance, `review_reason` (stable snake_case: `missing_package`, `blank_or_unknown_method`, `missing_payment`, `skipped_payment`, `null_amount`, `unrecognized_status`).

**Why:** Spec requires machine-readable reason and ops columns; log warnings can keep using the same reason string.

**Alternatives:** Email only from log scrape → fragile; free-form reason prose only → harder to filter.

### 3. `email_state` semantics stay coarse

**Choice:** Keep `LongMealBlockCancelRun.email_state` as today: `sent` after a successful digest for that date, `not_required` when both lists empty, `pending` on send/recipient failure. Do not add a second email-state column unless tests force it.

**Why:** Idempotency already keys off `email_state != sent`; both sections ship in one send.

**Alternatives:** Split `due_email_state` / `review_email_state` → migration noise for little gain.

### 4. Subject and summary

**Choice:** Subject like `[BeFood] Long meal-block digest (YYYY-MM-DD, due=N, review=M)`. Body summary: cancelled count (optional one-liner), due count + total due, review count. Tables styled like the existing due HTML (bordered cells, brand header).

**Why:** Makes empty-due / non-empty-review cases obvious in the inbox list.

### 5. Resume behavior

**Choice:** On resume when `email_state` is not `sent`, rebuild due **and** review lists for customers still active/eligible (same as today’s due rebuild), then send once. Do not re-cancel already cancelled.

**Why:** Preserves current resume model; review list must not depend on ephemeral logs.

## Risks / Trade-offs

- **[Risk] Large review lists → heavy HTML** → Mitigation: accept for current volumes (~single digits observed); if needed later, cap + “+N more in logs” (out of scope unless production spikes).
- **[Risk] Specs treat `long-meal-block-auto-cancel` as modified though main `openspec/specs/` may lack that capability** → Mitigation: delta lives under the established capability path from the completed change; sync/archive later as usual.
- **[Risk] Admins confuse due vs review and expect auto-cancel** → Mitigation: section titles and reason column; docs state review never auto-cancels.
- **[Trade-off] No XLSX attachment** → Faster ship; HTML table remains copy-pasteable.

## Migration Plan

1. Deploy code only (no schema required if `email_state` reused).
2. Next business-date gate after deploy sends the new digest shape for that day.
3. Already-completed historical runs do not backfill email.
4. Rollback: revert service; runs already `email_state=sent` stay sent.

## Open Questions

None deferred—combined digest and column set are fixed above for implementation.
