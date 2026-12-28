#!/usr/bin/env bash
# Idempotently install BeFood managed production cron jobs.
# Invoked by existing deploy.yml when this file is present — do not edit deploy YAML.
#
# Production EC2 host timezone is UTC (Etc/UTC). Ubuntu cron evaluates schedules in UTC.
# Business times are Asia/Dhaka (UTC+6, no DST). Do NOT use CRON_TZ — convert BD → UTC.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
AUTO_DELIVER_RUNNER="${PROJECT_DIR}/scripts/cron/run_auto_deliver.sh"
WALLET_THRESHOLD_RUNNER="${PROJECT_DIR}/scripts/cron/run_wallet_threshold_check.sh"
UNASSIGNED_DIGEST_RUNNER="${PROJECT_DIR}/scripts/cron/run_unassigned_delivery_digest.sh"
ENSURE_DELIVERIES_RUNNER="${PROJECT_DIR}/scripts/cron/run_ensure_subscription_deliveries.sh"
SUPPORT_AUTO_REPLY_RUNNER="${PROJECT_DIR}/scripts/cron/run_support_auto_replies.sh"
MONTHLY_DELIVERY_FEE_RUNNER="${PROJECT_DIR}/scripts/cron/run_monthly_delivery_fee_billing.sh"
LONG_MEAL_BLOCK_CANCEL_RUNNER="${PROJECT_DIR}/scripts/cron/run_cancel_long_meal_block_subscriptions.sh"
AUTO_MEAL_SKIP_RUNNER="${PROJECT_DIR}/scripts/cron/run_auto_skip_low_balance_meals.sh"
ANALYTICS_AGG_RUNNER="${PROJECT_DIR}/scripts/cron/run_aggregate_user_analytics.sh"
ANALYTICS_PURGE_RUNNER="${PROJECT_DIR}/scripts/cron/run_purge_user_analytics_events.sh"

BEGIN_MARK="# BEGIN BEFOOD-MANAGED"
END_MARK="# END BEFOOD-MANAGED"

# Wrappers resolve venv via scripts/cron/_cron_env.sh (sibling ../venv on production).
chmod +x "${AUTO_DELIVER_RUNNER}" 2>/dev/null || true
chmod +x "${WALLET_THRESHOLD_RUNNER}" 2>/dev/null || true
chmod +x "${UNASSIGNED_DIGEST_RUNNER}" 2>/dev/null || true
chmod +x "${ENSURE_DELIVERIES_RUNNER}" 2>/dev/null || true
chmod +x "${SUPPORT_AUTO_REPLY_RUNNER}" 2>/dev/null || true
chmod +x "${MONTHLY_DELIVERY_FEE_RUNNER}" 2>/dev/null || true
chmod +x "${LONG_MEAL_BLOCK_CANCEL_RUNNER}" 2>/dev/null || true
chmod +x "${AUTO_MEAL_SKIP_RUNNER}" 2>/dev/null || true
chmod +x "${ANALYTICS_AGG_RUNNER}" 2>/dev/null || true
chmod +x "${ANALYTICS_PURGE_RUNNER}" 2>/dev/null || true
chmod +x "${SCRIPT_DIR}/install_managed_cron.sh" 2>/dev/null || true

# UTC crontab hours (Asia/Dhaka business → UTC):
#   Lunch 15:00 BD → 09:00 UTC | Dinner 23:00 BD → 17:00 UTC
#   Wallet 08:00 BD → 02:00 UTC | Wallet 20:00 BD → 14:00 UTC
#   Unassigned digest: every minute UTC (gates on meal_off_deadline + 5m per period)
#   Subscription delivery ensure 04:00 BD → 22:00 UTC
#   Support auto-reply: every minute UTC (delay skew ±1 min acceptable)
#   Monthly delivery fee: 08:30/14:30/18:30 BD → 02:30/08:30/12:30 UTC
#   Long meal-block cancel: every minute UTC (gates on dinner_off_time - 1h)
#   Auto meal-skip: every minute UTC (gates on meal_off_deadline + 10m per period)
#   User analytics daily aggregate: 02:30 BD → 20:30 UTC (previous day)
#   Raw analytics event purge: weekly Sun 09:00 BD → 03:00 UTC
MANAGED_BLOCK=$(cat <<EOF
${BEGIN_MARK}
# Host cron timezone: UTC
# Business timezone: Asia/Dhaka
# Auto mark-delivered + wallet charge for scheduled meals (reuse mark_delivery).
0 9 * * * ${AUTO_DELIVER_RUNNER} lunch
0 17 * * * ${AUTO_DELIVER_RUNNER} dinner
# Wallet low-balance reminder + meal-stop + admin summary.
0 2 * * * ${WALLET_THRESHOLD_RUNNER}
0 14 * * * ${WALLET_THRESHOLD_RUNNER}
# Unassigned delivery digest (gates on meal_off + 5m; lunch/dinner independent).
* * * * * ${UNASSIGNED_DIGEST_RUNNER}
# Rolling-horizon subscription delivery ensure (safety net after publish).
0 22 * * * ${ENSURE_DELIVERIES_RUNNER}
# Support delayed auto-reply processor (every minute).
* * * * * ${SUPPORT_AUTO_REPLY_RUNNER}
# Monthly delivery-fee billing (window-gated; thrice daily).
30 2 * * * ${MONTHLY_DELIVERY_FEE_RUNNER}
30 8 * * * ${MONTHLY_DELIVERY_FEE_RUNNER}
30 12 * * * ${MONTHLY_DELIVERY_FEE_RUNNER}
# Long low-balance meal-block auto-cancel (gates on dinner_off - 1h).
* * * * * ${LONG_MEAL_BLOCK_CANCEL_RUNNER}
# Auto system-skip low-balance blocked scheduled meals (gates on cutoff + 10m).
* * * * * ${AUTO_MEAL_SKIP_RUNNER}
# Product analytics daily aggregates (previous Asia/Dhaka day).
30 20 * * * ${ANALYTICS_AGG_RUNNER}
# Product analytics raw-event retention purge (weekly).
0 3 * * 0 ${ANALYTICS_PURGE_RUNNER}
${END_MARK}
EOF
)

EXISTING="$(crontab -l 2>/dev/null || true)"
# Strip previous managed block (awk between markers inclusive).
FILTERED="$(printf '%s\n' "${EXISTING}" | awk -v b="${BEGIN_MARK}" -v e="${END_MARK}" '
  $0 == b {skip=1; next}
  $0 == e {skip=0; next}
  !skip {print}
')"

# Drop trailing blank lines then append managed block.
FILTERED="$(printf '%s\n' "${FILTERED}" | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}')"
NEW_CRON="$(printf '%s\n\n%s\n' "${FILTERED}" "${MANAGED_BLOCK}")"

printf '%s\n' "${NEW_CRON}" | crontab -
echo "Installed/updated BeFood managed cron jobs (UTC schedules; Asia/Dhaka business times)."
echo "  Auto-deliver: 09:00/17:00 UTC (= 15:00/23:00 Asia/Dhaka)"
echo "  Wallet-threshold: 02:00/14:00 UTC (= 08:00/20:00 Asia/Dhaka)"
echo "  Unassigned-delivery digest: 12:00/16:00 UTC (= 18:00/22:00 Asia/Dhaka)"
echo "  Subscription delivery ensure: 22:00 UTC (= 04:00 Asia/Dhaka)"
echo "  Support auto-reply: every minute UTC"
echo "  Monthly delivery-fee billing: 02:30/08:30/12:30 UTC (= 08:30/14:30/18:30 Asia/Dhaka)"
echo "  Long meal-block cancel: every minute UTC (gates on MealOffSettings dinner_off - 1h)"
echo "  Auto meal-skip: every minute UTC (gates on MealOffSettings cutoff + 10m)"
echo "  User analytics aggregate: 20:30 UTC (= 02:30 Asia/Dhaka next day)"
echo "  CRON_TZ is not used (host cron is UTC)."
echo "Project: ${PROJECT_DIR}"
crontab -l | sed -n "/${BEGIN_MARK}/,/${END_MARK}/p"
