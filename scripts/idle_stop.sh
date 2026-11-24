#!/usr/bin/env bash
# Powers this VM off after IDLE_MINUTES without activity, so an on-demand EC2 instance only
# runs (and only uses credit) while someone is calling. The AWS wake page
# (wake/lambda_function.py) starts it again. Run every minute by nepali-voice-idle.timer,
# installed by scripts/install_autostop.sh. EC2's default shutdown behaviour is "stop", so a
# poweroff stops the instance; it is not terminated.
#
# Activity, any of:
#   - a call in progress (the agent's /worker reports active_jobs > 0)
#   - someone logged in over SSH (`who`)
#   - a deploy in progress (rsync or `docker compose up` / build running), or a recent touch of
#     $KEEPALIVE: scripts/deploy_oracle.sh touches it at every step, because a deploy is a
#     series of short commands that a once-a-minute process check can miss entirely
# Booting counts as activity too: the stamp lives in /run (tmpfs), so it starts fresh at boot
# and a VM woken by the wake page gets IDLE_MINUTES for the first call.
set -euo pipefail

IDLE_MINUTES="${IDLE_MINUTES:-15}"
AGENT_WORKER_URL="${AGENT_WORKER_URL:-http://127.0.0.1:8081/worker}"
STAMP="${IDLE_STAMP:-/run/nepali-voice/last-active}"
KEEPALIVE="${IDLE_KEEPALIVE:-/tmp/nepali-voice-keepalive}"

now=$(date +%s)
mkdir -p "$(dirname "$STAMP")"
[ -s "$STAMP" ] || echo "$now" > "$STAMP"

active_calls() {
  # active_jobs is omitted from the JSON when it is 0. An unreachable agent counts as no calls:
  # a broken stack should not keep the VM (and the bill) running forever.
  curl -fsS -m 5 "$AGENT_WORKER_URL" 2>/dev/null \
    | python3 -c 'import json, sys; print(int(json.load(sys.stdin).get("active_jobs", 0)))' \
    2>/dev/null || echo 0
}

reason=""
calls=$(active_calls)
if [ "$calls" -gt 0 ]; then
  reason="$calls active call(s)"
elif [ -n "$(who)" ]; then
  reason="ssh session"
elif pgrep -f 'rsync --server|docker-compose compose .* up|docker-buildx' >/dev/null; then
  reason="deploy running"
fi

if [ -n "$reason" ]; then
  echo "$now" > "$STAMP"
  echo "active: $reason"
  exit 0
fi

last=$(cat "$STAMP")
touched=$(stat -c %Y "$KEEPALIVE" 2>/dev/null || echo 0)
[ "$touched" -le "$last" ] || last=$touched
idle_s=$((now - last))
limit_s=$((IDLE_MINUTES * 60))
if [ "$idle_s" -ge "$limit_s" ]; then
  echo "idle for $((idle_s / 60)) min (limit $IDLE_MINUTES): powering off"
  systemctl poweroff
else
  echo "idle for $((idle_s / 60)) min (limit $IDLE_MINUTES)"
fi
