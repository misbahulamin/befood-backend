#!/usr/bin/env bash
# Run subscription delivery ensure (production cron wrapper).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-ensure-subscription-deliveries.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-ensure-subscription-deliveries.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy ensure_subscription_deliveries; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) ensure_subscription_deliveries PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py ensure_subscription_deliveries
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
