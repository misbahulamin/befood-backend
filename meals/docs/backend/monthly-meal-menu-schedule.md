# Monthly Meal Menu Schedule

## 1. What is this?

After a **meal cycle plan** is finalized (how many times each ingredient is served in the month), admins build a **day-by-day calendar**: which date, lunch or dinner, which ingredients.

**Simple idea:**

1. Finalize a cycle plan for a package (Regular, Student, …) for a month.
2. Create a monthly menu schedule for that plan.
3. Assign ingredients to each required `(date, lunch|dinner)` slot — never more than the plan’s `servings_count`. Required periods come from the package `meal_period` (`lunch` → lunch only; `dinner` → dinner only; `both` → lunch and dinner).
4. Publish when every **required** slot has exactly one **main** protein (main count matches package expected servings for the month, not always `cycle.total_meals`). Publish also **locks** each slot’s subscriber `final_meal_price` (ingredient + operational + plan profit). Unpublish clears those snapshots; republish recomputes from catalog costs at that time.
5. Admin schedule detail also returns **Instant** pricing for the same cost basis using live `InstantMealSettings.profit_percent` (does not rewrite subscriber snapshots).
6. Kitchen uses the full month (admin only). Customers with an active order only see **today’s** menu after reveal times (default lunch 08:00, dinner 16:00, `Asia/Dhaka`).
7. Delivery wallet charges use the published slot final price — **not** package average `per_meal_rate` and **not** Instant display price.

**Who can use what:**

| Caller | Full month schedule | Reveal settings | Today menu |
| --- | --- | --- | --- |
| Verified admin | Yes | Yes | No (use admin schedule detail) |
| Verified customer | No | No | Yes (own active packages only) |
| Anonymous | No | No | No |

**Auth (admin):** `Authorization: Token <admin_token>`  
**Auth (customer):** `Authorization: Token <customer_token>` (email-verified `CUSTOMER`)

**Base path:** `/meals/`

---

## 2. Mental model

```
MealCycle (2026-07 → 31 days → 62 meals for both-period packages)
  └── MealCyclePlan (finalized) — Chicken × 20, Beef × 42, …
        └── MonthlyMenuSchedule (draft | published; exposes package meal_period)
              └── MonthlyMenuSlot (date + lunch|dinner; only periods required by package)
                    ├── final_meal_price_snapshot (subscriber, locked on publish)
                    ├── ingredient_cost_snapshot / operational_cost_snapshot / profit_snapshot
                    └── MonthlyMenuSlotItem (ingredient)
```

**Package `meal_period` → required slots:**

| Package `meal_period` | Required slots per day | Expected mains (monthly package, 31-day month) |
| --- | --- | --- |
| `lunch` | lunch only | 31 |
| `dinner` | dinner only | 31 |
| `both` (default / legacy) | lunch + dinner | 62 |

Out-of-period assignments (e.g. dinner on a lunch-only package) are rejected on save.

**Dual pricing (admin detail only):**

```text
subscriber: ingredient + operational + (ingredient × plan.profit_percent / 100)
instant:    ingredient + operational + (ingredient × InstantMealSettings.profit_percent / 100)
```

Shared helper: `meals.services.pricing.calculate_meal_price`. Frontend must not recalculate.

Changing Instant settings refreshes Instant ladder on the next `GET` schedule detail — **no republish** required. Subscriber snapshots stay locked.

Each **meal package × month** has its own schedule. Publishing Premium July never mutates Regular July.
| Concept | Meaning |
| --- | --- |
| Quota | From cycle plan line `servings_count` — hard cap on schedule assignments |
| Slot | One calendar date + `lunch` or `dinner` |
| Main | At most one plan-line `product_role=main` per slot; publish requires every **required** period filled |
| Role source | Slot validation/publish resolve `product_role` from linked `MealCyclePlanLine`, not the ingredient catalog |
| Customer hide | `is_customer_visible=false` ingredients stay on admin schedule; omitted from today-menu / package-menu |
| Sync | Suggest copying another package’s calendar without exceeding this package’s quotas |
| Reveal | Clock times when today’s lunch/dinner become visible to customers |

---

## 3. Permissions

| Endpoint area | Permission |
| --- | --- |
| `/meals/menu-schedules/` | `IsVerifiedAdmin` |
| `/meals/menu-reveal-settings/` | `IsVerifiedAdmin` |
| `/meals/today-menu/` | `IsVerifiedCustomer` |

---

## 4. Endpoint grid

| Method | Endpoint | Why |
| --- | --- | --- |
| CRUD | `/meals/menu-schedules/` | Create/list/detail/patch notes/delete draft |
| `PUT` | `/meals/menu-schedules/{id}/assignments/` | Replace full-month matrix |
| `GET` | `/meals/menu-schedules/{id}/quota-summary/` | Planned / used / remaining / lunch·dinner counts |
| `POST` | `/meals/menu-schedules/{id}/publish/` | Lock for customers + kitchen published source |
| `POST` | `/meals/menu-schedules/{id}/unpublish/` | Back to draft for edits |
| `POST` | `/meals/menu-schedules/{id}/sync-suggestions/` | Suggest from another package schedule |
| `POST` | `/meals/menu-schedules/{id}/apply-sync/` | Apply suggestion (or explicit assignments) |
| `GET`/`PATCH` | `/meals/menu-reveal-settings/` | Lunch/dinner reveal clocks + timezone |
| `GET` | `/meals/today-menu/` | Customer today’s visible periods |

Swagger tags: **Admin Meal Menu Schedule**, **Customer Today Menu**.

---

## 5. Full admin workflow (call order)

```mermaid
sequenceDiagram
    participant Admin
    participant API

    Admin->>API: Finalize cycle plan (existing)
    Admin->>API: POST /meals/menu-schedules/ {plan_id}
    Admin->>API: PUT .../assignments/ (date + period + ingredients)
    Admin->>API: GET .../quota-summary/
    opt Cross-package
        Admin->>API: POST target/sync-suggestions/ {source_schedule_id}
        Admin->>API: POST target/apply-sync/ {source_schedule_id}
    end
    Admin->>API: POST .../publish/
    Note over Admin,API: Publish returns after status+price snapshot; delivery ensure is async
    Note over Admin,API: Kitchen reads full schedule; customers use today-menu
```

### Step-by-step

1. Login as verified admin.
2. Ensure cycle plan for the package/month is **finalized**.
3. `POST /meals/menu-schedules/` with `plan_id`.
4. `PUT .../assignments/` with all slots you want to set (bulk replace).
5. Check `GET .../quota-summary/` — no `over_quota`, mains progressing toward full month.
6. Optionally sync another package from a source schedule.
7. `POST .../publish/` when every **required** date×period (per package `meal_period`) has exactly one main (locks per-slot `final_meal_price`). Lunch-only may publish with dinner empty; `both` still requires lunch and dinner.
8. Optionally `PATCH /meals/menu-reveal-settings/` for reveal clocks.
9. To edit again: `POST .../unpublish/` (clears slot price snapshots) → edit → publish.
10. To reopen the **cycle plan**: unpublish schedule first if published; draft schedule and assignments are **preserved** on reopen. Sibling packages are never mutated.
11. When the **servings matrix** is saved on a draft plan (`PUT .../lines/`), excess draft schedule assignments are **auto-trimmed** to match lower quotas (latest dates/dinner first). Ingredients removed from the plan lose all schedule assignments. Increases do not auto-add slots.

### Publish vs async subscription delivery ensure

`POST .../publish/` validates mains/quotas, snapshots prices, sets `status=published`, and returns **immediately** with the same `MonthlyMenuScheduleSerializer` body. It does **not** wait for rolling-horizon `OrderDelivery` creation for every active subscriber.

After a successful publish commit:

1. The backend enqueues `ensure_active_subscription_deliveries_for_meal(meal_id)` on a daemon thread (`transaction.on_commit` + same pattern as admin push).
2. Only **ACTIVE** subscriptions for the **published package** are processed (other packages are untouched by this post-publish job).
3. A daily managed cron (`0 22 * * *` UTC = 04:00 Asia/Dhaka) runs `ensure_subscription_deliveries` for **all** active subscriptions as a safety net (`scripts/cron/run_ensure_subscription_deliveries.sh`).

**Eventual consistency:** for a few seconds after a large publish, some subscribers may still be missing new month slots. Refresh the admin delivery / subscription delivery list shortly after publish, or wait for the nightly cron.

**Swagger verify:**

1. Publish a complete draft → expect `200` and `status: published` quickly (no Network Error / gateway timeout).
2. Open a matching-package subscriber’s delivery list → missing horizon slots for the published month appear shortly after.
3. Confirm an unrelated package’s subscribers were not required for that publish’s ensure work.

---

## 6. Request / response examples

### 6.1 Create schedule

`POST /meals/menu-schedules/`

```json
{
  "plan_id": 12,
  "notes": "July Regular kitchen calendar"
}
```

Success `201` (important fields):

```json
{
  "id": 1,
  "plan": 12,
  "cycle_year": 2026,
  "cycle_month": 7,
  "meal_category_name": "Regular Package",
  "meal_period": "both",
  "status": "draft",
  "assignments": [],
  "quota_summary": [
    {
      "ingredient_id": 1,
      "ingredient_name": "Chicken",
      "product_role": "main",
      "planned": 20,
      "used": 0,
      "remaining": 20,
      "lunch_count": 0,
      "dinner_count": 0,
      "over_quota": false
    }
  ]
}
```

### 6.1b Published schedule detail — dual pricing

`GET /meals/menu-schedules/{public_id}/` (verified admin)

Each assignment with publish snapshots includes additive fields (legacy `final_meal_price` = subscriber):

```json
{
  "service_date": "2026-07-01",
  "meal_period": "lunch",
  "ingredients": [{"id": 1, "name": "Fish", "product_role": "main"}],
  "final_meal_price": "59.24",
  "selected_ingredients_cost": "48.15",
  "operational_cost": "4.13",
  "subscriber_pricing": {
    "profit_percent": "14.45",
    "profit_amount": "6.96",
    "final_price": "59.24"
  },
  "instant_pricing": {
    "profit_percent": "70.00",
    "profit_amount": "33.71",
    "final_price": "85.99"
  },
  "subscriber_price": "59.24",
  "instant_price": "85.99"
}
```

Notes:

- Amounts use project money precision (`ROUND_HALF_UP` to 0.01). Example: `48.15 × 70%` → `33.71`, Instant final `85.99`.
- Draft / missing snapshots: dual fields are `null` (no fabricated `0.00` prices).
- Customer-visible serializers do not receive Instant margin internals.

### 6.2 Bulk assignments

`PUT /meals/menu-schedules/1/assignments/`

```json
{
  "assignments": [
    {
      "service_date": "2026-07-22",
      "meal_period": "lunch",
      "ingredient_ids": [1, 3]
    },
    {
      "service_date": "2026-07-22",
      "meal_period": "dinner",
      "ingredient_ids": [2, 3]
    }
  ]
}
```

- `meal_period`: `lunch` | `dinner`
- Dates must fall in the cycle month
- Ingredients must exist on the linked cycle plan
- Counts must not exceed plan `servings_count`
- At most one `main` per slot

### 6.3 Sync suggestion + apply

`POST /meals/menu-schedules/2/sync-suggestions/`

```json
{ "source_schedule_id": 1 }
```

Response includes `assignments`, `unfilled_main_slots`, `remaining_quota`, `divergence_warnings`.

`POST /meals/menu-schedules/2/apply-sync/`

```json
{ "source_schedule_id": 1 }
```

Or pass explicit `assignments` (same shape as bulk PUT). Target must be **draft**.

Unequal quotas (Regular Chicken 12, Student Chicken 10): Student suggestion mirrors at most 10 Chicken slots.

### 6.4 Reveal settings

`GET /meals/menu-reveal-settings/`

```json
{
  "timezone": "Asia/Dhaka",
  "lunch_reveal_time": "08:00:00",
  "dinner_reveal_time": "16:00:00",
  "updated_at": "2026-07-22T12:00:00Z"
}
```

`PATCH /meals/menu-reveal-settings/`

```json
{
  "lunch_reveal_time": "07:30:00",
  "dinner_reveal_time": "15:30:00"
}
```

### 6.5 Customer today menu

`GET /meals/today-menu/`

Requires verified customer token and an **active non-cancelled order** covering today’s business-local date for that meal package. Schedule for that month must be **published**.

Example after lunch reveal, before dinner:

```json
{
  "service_date": "2026-07-22",
  "timezone": "Asia/Dhaka",
  "lunch_reveal_time": "08:00",
  "dinner_reveal_time": "16:00",
  "visible_periods": ["lunch"],
  "packages": [
    {
      "meal_category_id": 5,
      "meal_name": "Regular Package",
      "order_id": 99,
      "service_date": "2026-07-22",
      "schedule_published": true,
      "periods": [
        {
          "meal_period": "lunch",
          "ingredients": [
            { "id": 1, "name": "Chicken", "product_role": "main" },
            { "id": 3, "name": "Rice", "product_role": "staple" }
          ]
        }
      ]
    }
  ]
}
```

After dinner reveal, `visible_periods` is `["lunch", "dinner"]` and both period blocks are included.

---

## 7. Business validation rules

| Rule | When |
| --- | --- |
| Plan must be finalized | Create schedule |
| One schedule per plan | Create schedule |
| Ingredient on plan | Assign / sync apply |
| Used ≤ planned servings | Assign / sync apply |
| ≤ 1 main per slot | Assign / sync apply |
| Every required period slot has exactly 1 main (per package meal_period) | Publish |
| Out-of-period slot rejected for lunch-/dinner-only packages | Assign / sync apply |
| Non-mains may under-fill | Publish allowed |
| Published schedule blocks plan reopen | Reopen cycle plan |
| Draft schedule preserved on plan reopen | Reopen cycle plan |
| Servings matrix save trims over-quota draft assignments | `PUT .../cycle-plans/{id}/lines/` on draft plan |
| Published schedule not editable | Must unpublish first |

---

## 8. Errors (cheat sheet)

| Situation | Status | Notes |
| --- | --- | --- |
| Draft plan schedule create | 400 | `plan` message |
| Quota exceeded | 400 | `quota` |
| Two mains on one slot | 400 | `assignments` |
| Publish incomplete | 400 | `incomplete_slots` list |
| Reopen with published schedule | 400 | `menu_schedule` |
| Customer hits schedule APIs | 401/403 | Admin only |
| Today menu without auth | 401 | |
| Today menu no active order | 200 | `packages: []` |

---

## 9. How to verify

```bash
python manage.py test meals.tests.test_monthly_menu_schedule
python manage.py test orders.tests.test_customer_subscription
```

Manual checklist (Swagger `/api/docs/`):

- [ ] Finalize a cycle plan
- [ ] Create menu schedule from that plan
- [ ] Reject schedule from draft plan
- [ ] PUT assignments; overflow rejected
- [ ] Publish fails until all mains filled; then succeeds **quickly** (async ensure)
- [ ] Matching-package subscriber slots appear shortly after publish; other packages unchanged
- [ ] Sync Student from Regular with unequal chicken quotas
- [ ] Customer without order sees empty packages
- [ ] Customer with order sees lunch only after 08:00, dinner after 16:00
- [ ] Reopen blocked while schedule published; draft schedule preserved on reopen

Managed cron (delivery ensure safety net):

| Business (Asia/Dhaka) | UTC crontab | Wrapper |
| --- | --- | --- |
| 04:00 | `0 22 * * *` | `scripts/cron/run_ensure_subscription_deliveries.sh` |

Log: `logs/cron-ensure-subscription-deliveries.log`. Installer: `scripts/cron/install_managed_cron.sh`.

---

## 10. Related

- Cycle costing doc: [`meal-cycle-management.md`](./meal-cycle-management.md)
- Subscription rolling slots: [`../../orders/docs/backend/customer-meal-subscription.md`](../../orders/docs/backend/customer-meal-subscription.md)
- OpenSpec change: `openspec/changes/fix-menu-schedule-publish-timeout/`
