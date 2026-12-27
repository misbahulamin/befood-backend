#!/usr/bin/env bash
# Process due Support Auto Reply pending jobs (production cron wrapper).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-support-auto-replies.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-support-auto-replies.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy support_auto_replies; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) process_support_auto_replies PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py process_support_auto_replies
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
