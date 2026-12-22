#!/usr/bin/env bash

set -euo pipefail

R="${1:-0}"
G="${2:-0}"
B="${3:-0}"
PATCH_SIZE="${PG_CCSS_PATCH_SIZE:-18}"
SIGNAL_MODE="${PG_CCSS_SIGNAL_MODE:-sdr}"
MAX_LUMA="${PG_CCSS_MAX_LUMA:-1000}"
SETTLE_SEC="${PG_CCSS_SETTLE_SEC:-0.8}"

# A patch that was not drawn is answered with HTTP 200 too, and another
# "pattern" than "patch" was drawn instead of it (the output was stopped).
# ccxxmake measures whatever this command returns, so ccss_create.py ends the
# run on the line below.
drawn=0
for attempt in 1 2 3; do
 (( attempt > 1 )) && sleep 1
 answer=$(curl -s --max-time 10 http://127.0.0.1/api/pattern \
  -X POST \
  -H 'Content-Type: application/json' \
  -d "{\"name\":\"patch\",\"r\":${R},\"g\":${G},\"b\":${B},\"size\":${PATCH_SIZE},\"input_max\":255,\"signal_mode\":\"${SIGNAL_MODE}\",\"max_luma\":${MAX_LUMA}}" \
  2>/dev/null || true)
 [[ "$answer" == '{"status":"ok","pattern":"patch"'*'}' ]] && drawn=1 && break
 [[ "$answer" == *'"refused":true'* ]] && break
done
if (( ! drawn )); then
 message=$(printf '%s' "$answer" | sed -n 's/.*"message"[[:space:]]*:[[:space:]]*"\([^"\\]*\).*/\1/p')
 [[ "$answer" == '{"status":"ok"'*'}' ]] && message="the output was stopped"
 echo "PATCH NOT SHOWN: ${message:-the generator did not answer}" >&2
 exit 1
fi

sleep "$SETTLE_SEC"