#!/usr/bin/env bash
# Purge raw analytics events older than ANALYTICS_RAW_EVENT_RETENTION_DAYS.
# Host cron runs in UTC. Weekly Sunday 03:00 UTC ≈ 09:00 Asia/Dhaka.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-purge-user-analytics-events.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-purge-user-analytics-events.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy purge_user_analytics_events; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) purge_user_analytics_events PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py purge_user_analytics_events
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
