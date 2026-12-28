#!/usr/bin/env bash
# System-skip low-balance blocked scheduled meals after cutoff+10 (production cron wrapper).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-auto-skip-low-balance-meals.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-auto-skip-low-balance-meals.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy auto_skip_low_balance_meals; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) auto_skip_low_balance_meals PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py auto_skip_low_balance_meals
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
