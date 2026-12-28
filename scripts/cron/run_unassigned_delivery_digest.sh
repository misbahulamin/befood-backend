#!/usr/bin/env bash
# Run unassigned-delivery admin digest (production cron wrapper).
# Self-gates on MealOffSettings meal-off + 5m for lunch and dinner independently.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/_cron_env.sh"

mkdir -p "${PROJECT_DIR}/logs" "${PROJECT_DIR}/tmp/locks"
LOG_FILE="${PROJECT_DIR}/logs/cron-unassigned-delivery-digest.log"
LOCK_FILE="${PROJECT_DIR}/tmp/locks/cron-wrapper-unassigned-delivery-digest.lock"

{
  if command -v flock >/dev/null 2>&1; then
    flock -n 9 || {
      echo "===== $(date -Is) lock busy unassigned_delivery_digest; exiting ====="
      exit 0
    }
  fi
  echo "===== $(date -Is) send_unassigned_delivery_digest PYTHON_BIN=${PYTHON_BIN} ====="
  "${PYTHON_BIN}" manage.py send_unassigned_delivery_digest
} 9>"${LOCK_FILE}" >>"${LOG_FILE}" 2>&1
