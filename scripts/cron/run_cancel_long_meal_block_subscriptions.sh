#!/usr/bin/env bash
# Cancel over-long low-balance meal-block subscriptions (production cron wrapper).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-cancel-long-meal-block-subscriptions.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-cancel-long-meal-block-subscriptions.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy cancel_long_meal_block_subscriptions; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) cancel_long_meal_block_subscriptions PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py cancel_long_meal_block_subscriptions
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
