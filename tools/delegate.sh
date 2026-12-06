#!/usr/bin/env bash
# Usage: tools/delegate.sh LABEL [local_worker args...]
# Runs one worker task from the repository root, saves the full report to
# worker_logs/LABEL.out and prints the per-attempt summary.
cd "$(dirname "$0")/.." || exit 2
mkdir -p worker_logs
label="$1"; shift
py tools/run_worker.py --label "$label" --project . "$@" > "worker_logs/$label.out" 2>&1
code=$?
grep -E "^\[checks\]|^STATUS|^SAVED|large context" "worker_logs/$label.out"
echo "exit $code"
exit $code
