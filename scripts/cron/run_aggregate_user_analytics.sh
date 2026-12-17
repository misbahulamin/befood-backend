#!/usr/bin/env bash
# Daily product analytics aggregation (Asia/Dhaka previous day; host cron in UTC).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-aggregate-user-analytics.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-aggregate-user-analytics.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy aggregate_user_analytics_daily; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) aggregate_user_analytics_daily PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py aggregate_user_analytics_daily
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
