#!/usr/bin/env bash
# Wait until the local Vespa config server (19071) answers health checks,
# or exit non-zero after a timeout.
#
# The container query endpoint (8080) only starts serving AFTER the
# application package is deployed, so this script deliberately does not wait
# for it — deploy first, then check 8080.
#
# Usage: bash scripts/wait_for_vespa.sh [timeout_seconds]

set -u
TIMEOUT="${1:-300}"
ELAPSED=0

until curl -sf -o /dev/null "http://localhost:19071/state/v1/health" 2>/dev/null; do
    if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
        echo "timeout waiting for config server health (19071)" >&2
        exit 1
    fi
    sleep 5
    ELAPSED=$((ELAPSED + 5))
done
echo "config server is up (19071) — deploy the app package next"
