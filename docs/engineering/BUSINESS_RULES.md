# Business rules

Derived from the code on `main` in December 2026. Numbers marked *default* are configurable by an
admin, so the live value can differ. The owner's Master Project Context has not been merged into
this file yet; where they differ, ask the owner.

## Customer wallet

- `balance = recharge_balance + commission_balance`. Meal and fee charges use commission first.
- Commission can be spent on meals but cannot be withdrawn.
- **Recharge:** the customer pays by bKash, Nagad or bank and submits the unique transaction id.
  An admin approves it, and only then is the wallet credited. Minimum 500 BDT (*default*).
- **Online recharge (SSLCOMMERZ sandbox, off in production):** credited automatically, once, after the
  gateway confirms the exact amount. See `wallet/docs/backend/sslcommerz-sandbox-recharge.md`.
- **Withdrawal:** the request reserves the gross amount at once. Approval pays out and debits the
  admin wallet by the net payout. Rejection returns the reserved amount.
- **Withdrawable amount:** with an active subscription, recharge balance minus the meal-stop
  threshold. Otherwise, recharge balance minus meals that are past their cutoff but not yet charged.
- The admin wallet tracks money held: recharges add to it, withdrawals reduce it. A meal charge
  does not credit it.

## Balance thresholds

| Threshold | Default (BDT) | Effect |
| --- | --- | --- |
| Subscribe minimum | 500 | Needed to start a subscription |
| Reminder | 300 | Low-balance reminder |
| Meal stop | 200 | Meals are blocked |

- The order must stay subscribe > reminder > meal stop ≥ 0.
- A blocked customer's meals are skipped automatically 10 minutes after each cutoff.
- A credit that restores the balance resumes service. Slots already past cutoff that day are skipped.
- A block longer than the maximum (45 days, *default*) cancels the subscription automatically.

## Subscriptions

- One active subscription per customer, enforced by a database constraint.
- Cancelling removes only meals whose cutoff has not passed. Meals past cutoff are still served and
  charged. Cancelling twice has no extra effect.
- A plan that is not marked free delivery has a delivery fee method (per meal or monthly). Free-delivery plans have no fee.

## Meals and charging

- An **Item** is a dish on the menu, such as khichuri or fish. It was called `Ingredient` until
  2026-12-28. The table `meals_ingredient`, the `ingredient*` API fields and the address
  `/meals/ingredients/` keep the old name for live data and installed apps; the current address is
  `/meals/items/`. What a dish is cooked with is a separate concept and is not modelled yet.
- Meal-off cutoffs on the service date, Asia/Dhaka: lunch 00:00, dinner 16:00 (*default*).
  At the cutoff itself a change is still allowed.
- A meal is charged only when it is marked delivered, once per delivery.
- The amount is the final price snapshot of the published menu slot. With no price, the meal is not
  marked delivered and an error is returned.
- Delivered, skipped and missed are final states.
- Lunch is marked delivered automatically at 15:00 and dinner at 23:00.

## Delivery fee

- Per meal: 20 BDT (*default*). Monthly: 200 for lunch, 200 for dinner (*default*); customers who
  take both pay by the tier of their delivery sub-location.
- Monthly fees are collected from the 5th to the 15th (*default*), once per customer and month.
- Automatic collection is off by default. Turning it on starts charging customers.
- Automatic collection waits until the customer has one charged meal in that month. The first month of
  a customer's first subscription is prorated by calendar days.

## Guest and test meals

- **Guest meal:** active subscribers only, paid from the wallet in advance: slot price plus a
  10 BDT box charge. At most 10 per request and 10 per month (*default*). The customer can cancel
  until the meal-off cutoff, and the full amount returns to the recharge balance once.
- **Test meal:** customers without a subscription, 2 in a lifetime (*default*), plus the box charge.
  Payment is manual, and the wallet is not debited. A cancelled test meal does not use up the limit.

## Referral and Onahar

- The referrer earns 5% (*default*) of the referred customer's charged meal, into commission balance.
- It is paid only when both have an active subscription and the referrer's meal for the same date
  and period was delivered.
- Onahar is the charity meal fund, with a target of 50 meals (*default*).

## Where the rules live

| Rule | Code |
| --- | --- |
| Balance changes | `wallet/services/ledger.py`, `wallet/services/funding.py` |
| Thresholds and blocks | `orders/services/wallet_balance_thresholds.py` |
| Cutoffs and meal-off | `orders/services/meal_off.py` |
| Automatic cancellation | `orders/services/long_meal_block_cancel.py` |
| Monthly fee | `wallet/services/monthly_delivery_fee_billing.py` |
| Slot price | `meals/services/slot_pricing.py` |
| Referral | `referrals/services/` |

Change a rule in its service, its OpenSpec spec, its tests and this file together.
