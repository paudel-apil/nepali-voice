#!/usr/bin/env bash
# Synthesize a sentence with the running model server, transcribe it back, and play it.
#   scripts/smoke_tts.sh ["नेपाली वाक्य"]
# Server URL and API key come from application.yml (agent.models_url, shared.models_api_key);
# MODELS_URL / MODELS_API_KEY environment variables override them.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="uv run --project $ROOT python"

TEXT="${1:-नमस्ते, तपाईंलाई कस्तो छ?}"
OUT="${TMPDIR:-/tmp}/nepali_tts_smoke.pcm"

# One line each: URL, API key (may be empty), JSON request body (escaped properly).
mapfile -t CFG < <(cd "$ROOT" && $PY - "$TEXT" <<'EOF'
import json, os, sys
from common.yaml_config import config_path, load_sections
cfg = load_sections(config_path(), {"agent": "", "shared": ""})
print(os.environ.get("MODELS_URL") or cfg.get("models_url") or "http://localhost:9000")
print(os.environ.get("MODELS_API_KEY") or cfg.get("models_api_key") or "")
print(json.dumps({"text": sys.argv[1]}, ensure_ascii=False))
EOF
)
URL="${CFG[0]%/}"
AUTH=()
[ -n "${CFG[1]}" ] && AUTH=(-H "X-API-Key: ${CFG[1]}")

SR=$(curl -fsS -D - -o "$OUT" -X POST "$URL/v1/tts/synthesize" "${AUTH[@]}" \
  -H "Content-Type: application/json" --data-binary "${CFG[2]}" \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="x-sample-rate"{print $2}')
echo "synthesized $(stat -c %s "$OUT") bytes @ ${SR} Hz -> $OUT"

echo -n "ASR round trip: "
curl -fsS -X POST "$URL/v1/asr/transcribe?sr=$SR" "${AUTH[@]}" \
  -H "Content-Type: application/octet-stream" --data-binary @"$OUT"
echo

if command -v ffplay >/dev/null; then
  ffplay -loglevel error -autoexit -nodisp -f s16le -ar "$SR" -ch_layout mono "$OUT"
fi
