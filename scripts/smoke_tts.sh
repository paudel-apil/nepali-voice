#!/usr/bin/env bash
# Synthesize a sentence with the running model server, play it, and transcribe it back.
#   scripts/smoke_tts.sh ["नेपाली वाक्य"]   (needs the server on $MODELS_URL, default localhost:9000)
set -euo pipefail

URL="${MODELS_URL:-http://localhost:9000}"
TEXT="${1:-नमस्ते, तपाईंलाई कस्तो छ?}"
OUT="${TMPDIR:-/tmp}/nepali_tts_smoke.pcm"
AUTH=()
[ -n "${MODELS_API_KEY:-}" ] && AUTH=(-H "X-API-Key: $MODELS_API_KEY")

SR=$(curl -fsS -D - -o "$OUT" -X POST "$URL/v1/tts/synthesize" "${AUTH[@]}" \
  -H "Content-Type: application/json" \
  -d "$(printf '{"text": "%s"}' "$TEXT")" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-sample-rate"{print $2}')
echo "synthesized $(stat -c %s "$OUT") bytes @ ${SR} Hz -> $OUT"

echo -n "ASR round trip: "
curl -fsS -X POST "$URL/v1/asr/transcribe?sr=$SR" "${AUTH[@]}" \
  -H "Content-Type: application/octet-stream" --data-binary @"$OUT"
echo

if command -v ffplay >/dev/null; then
  ffplay -loglevel error -autoexit -nodisp -f s16le -ar "$SR" -ch_layout mono "$OUT"
fi
