#!/usr/bin/env bash
# Process monthly delivery-fee billings (production cron wrapper).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-monthly-delivery-fee-billing.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-monthly-delivery-fee-billing.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy monthly_delivery_fee_billing; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) process_monthly_delivery_fee_billing PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py process_monthly_delivery_fee_billing
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
