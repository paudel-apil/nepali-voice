#!/usr/bin/env bash
# Deploy (or update) the whole stack on the VM prepared by scripts/provision_oracle.sh.
#   scripts/deploy_oracle.sh <user@host>
# Run from your PC in the repo root's checkout, after scripts/setup_vendor.sh and with the model
# files in asr/ and tts/. Sends the code, vendor/ and model files (rsync, checksum-based: unchanged
# model files are not re-sent) and application.yml (chmod 600), then builds and starts
# docker/compose.oracle.yml and smoke-tests it. No .env / EnvironmentFile: all settings come
# from application.yml.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 <user@host>" >&2; exit 2; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR=/srv/nepali_voice
COMPOSE="docker compose -f docker/compose.oracle.yml"
# Absolute path: the file is validated after `cd "$ROOT"` but uploaded from the current
# directory, so a relative APP_CONFIG must resolve to the same file in both places.
CONFIG="$(realpath -m -- "${APP_CONFIG:-$ROOT/application.yml}")"
HEALTH_TIMEOUT_S="${HEALTH_TIMEOUT_S:-1800}"  # the first arm64 build + model load is slow
SSH=(ssh -o ConnectTimeout=15 -o ServerAliveInterval=30 -o ServerAliveCountMax=10 "$TARGET")
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="uv run --project $ROOT python"

log() { printf '\n==> %s\n' "$*"; }
die() { echo "error: $*" >&2; exit 1; }

log "Checking local files"
[ -f "$CONFIG" ] || die "$CONFIG not found (template: application.example.yml)"
for f in vendor/Matcha-TTS vendor/NeMo asr/indicconformer_ne_full_ft.nemo tts/last.ckpt \
  tts/hifigan_univ_v1; do
  [ -e "$ROOT/$f" ] || die "$f is missing (scripts/setup_vendor.sh, README -> Model files)"
done

log "Checking $CONFIG"
# Prints the public domain on success; exits non-zero with the problems otherwise.
DOMAIN=$(cd "$ROOT" && APP_CONFIG="$CONFIG" $PY - <<'EOF'
import re, sys
from common.yaml_config import config_path, load_sections

# Placeholders (YOUR_...) and empty values are dropped by load_sections, i.e. count as unset.
cfg = load_sections(config_path(), {"livekit": "livekit.", "groq": "groq.", "web": "web.",
                                    "shared": "shared."})
problems = [f"{key} is not set" for key in (
    "livekit.url", "livekit.api_key", "livekit.api_secret", "groq.api_key",
    "web.access_code", "web.public_domain") if key not in cfg]
url = str(cfg.get("livekit.url", ""))
if url and not url.startswith("wss://"):
    problems.append("livekit.url must be the public wss:// URL (browsers connect to it)")
code = cfg.get("web.access_code")
if code is not None and not isinstance(code, str):
    problems.append('web.access_code must be quoted, e.g. access_code: "0123"')
elif isinstance(code, str) and len(code) < 8:
    problems.append("web.access_code is too short: the page is public, use 8+ characters")
domain = str(cfg.get("web.public_domain", ""))
if domain and not re.fullmatch(r"(?=.{1,253}$)([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}", domain):
    problems.append(f"web.public_domain {domain!r} is not a hostname (no scheme, port or path)")
if problems:
    sys.exit("refusing to deploy:\n  - " + "\n  - ".join(problems))
if "shared.models_api_key" not in cfg:
    print("warning: shared.models_api_key is not set (recommended, defense in depth)",
          file=sys.stderr)
print(domain)
EOF
) || exit 1
echo "public domain: $DOMAIN"

log "Connecting to $TARGET"
# Every remote step touches the keep-alive file, so scripts/idle_stop.sh (the AWS auto-stop)
# never powers the VM off between the short commands of a deploy.
KEEPALIVE="touch /tmp/nepali-voice-keepalive"
"${SSH[@]}" "$KEEPALIVE" \
  || die "cannot ssh to $TARGET: check the VM's IP, the user (ubuntu) and your SSH key"
"${SSH[@]}" "test -d $APP_DIR && test -w $APP_DIR" \
  || die "$APP_DIR is missing or not writable: run scripts/provision_oracle.sh on the VM first"

log "Copying the repo to $TARGET:$APP_DIR"
# --checksum: re-send only files whose content changed (the model files are ~800 MB).
# Excluded paths are also protected from --delete on the VM.
rsync -az --checksum --delete --human-readable --info=stats1 \
  --exclude .git/ --exclude 'vendor/*/.git/' --exclude .venv/ --exclude __pycache__/ \
  --exclude .pytest_cache/ --exclude .ruff_cache/ --exclude .idea/ --exclude .claude/ \
  --exclude .mcp.json --exclude '*.wav' --exclude '*.pcm' \
  --exclude .env --exclude '.env.*' --exclude '*.egg-info/' \
  --exclude /application.yml --exclude /docker/caddy-site.caddy \
  "$ROOT/" "$TARGET:$APP_DIR/"

log "Copying application.yml (chmod 600)"
local_sum=$(sha256sum "$CONFIG" | cut -d' ' -f1)
remote_sum=$("${SSH[@]}" "sha256sum $APP_DIR/application.yml 2>/dev/null | cut -d' ' -f1" || true)
CONFIG_CHANGED=0
if [ "$local_sum" != "$remote_sum" ]; then
  # Create it 600 first so the secrets are never readable by others, even briefly.
  "${SSH[@]}" "umask 077 && touch $APP_DIR/application.yml && chmod 600 $APP_DIR/application.yml"
  scp -q "$CONFIG" "$TARGET:$APP_DIR/application.yml"
  CONFIG_CHANGED=1
  echo "updated"
else
  echo "unchanged"
fi
"${SSH[@]}" "chmod 600 $APP_DIR/application.yml"

log "Building and starting the stack (the first arm64 build takes a long time)"
"${SSH[@]}" bash -s -- "$DOMAIN" "$CONFIG_CHANGED" <<EOF
set -euo pipefail
$KEEPALIVE
cd $APP_DIR
domain="\$1"; config_changed="\$2"
# Caddy's site address, from web.public_domain (see docker/Caddyfile).
printf '%s {\n\timport nepali_voice\n}\n' "\$domain" > docker/caddy-site.caddy.new
# Rewrite in place (same inode) so the running container's bind mount sees the change.
cat docker/caddy-site.caddy.new > docker/caddy-site.caddy && rm docker/caddy-site.caddy.new

# The services read application.yml only at startup.
if [ "\$config_changed" = 1 ]; then
  $COMPOSE up -d --build --force-recreate --wait --wait-timeout $HEALTH_TIMEOUT_S
else
  $COMPOSE up -d --build --wait --wait-timeout $HEALTH_TIMEOUT_S
fi
# docker/Caddyfile is a single-file bind mount and rsync replaces changed files (new inode), so
# the running container keeps the old one: recreate Caddy when it differs. Otherwise a graceful
# reload picks up a new site address.
if ! $COMPOSE exec -T caddy cat /etc/caddy/Caddyfile | cmp -s - docker/Caddyfile; then
  $COMPOSE up -d --force-recreate caddy
else
  $COMPOSE exec -T caddy caddy reload --config /etc/caddy/Caddyfile
fi
docker image prune -f >/dev/null
EOF

log "Waiting for the model server to become healthy (up to ${HEALTH_TIMEOUT_S}s)"
deadline=$((SECONDS + HEALTH_TIMEOUT_S))
while :; do
  status=$("${SSH[@]}" "$KEEPALIVE; cd $APP_DIR && docker inspect -f '{{.State.Health.Status}}' \
    \$($COMPOSE ps -q models)" 2>/dev/null || echo unknown)
  echo "models: $status"
  [ "$status" = healthy ] && break
  [ "$status" = unhealthy ] && die "models is unhealthy: $COMPOSE logs models"
  [ "$SECONDS" -lt "$deadline" ] || die "timed out; check: $COMPOSE logs models"
  sleep 15
done

log "Smoke test inside the compose network"
"${SSH[@]}" "$KEEPALIVE; cd $APP_DIR && $COMPOSE exec -T models python -" <<'EOF'
import httpx
from common.yaml_config import config_path, load_sections

key = load_sections(config_path(), {"shared": ""}).get("models_api_key") or ""
headers = {"X-API-Key": str(key)} if key else {}
with httpx.Client(base_url="http://localhost:9000", headers=headers, timeout=120) as c:
    print("health:", c.get("/v1/health").json())
    r = c.post("/v1/tts/synthesize", json={"text": "नमस्ते, म तपाईंलाई के सहयोग गर्न सक्छु?"})
    r.raise_for_status()
    sr = int(r.headers["x-sample-rate"])
    assert len(r.content) > sr // 2, "TTS returned almost no audio"
    print(f"tts: {len(r.content) / 2 / sr:.2f} s of audio at {sr} Hz")
    asr = c.post(f"/v1/asr/transcribe?sr={sr}", content=r.content)
    asr.raise_for_status()
    print("asr round trip:", asr.json()["text"])
EOF
"${SSH[@]}" "cd $APP_DIR && $COMPOSE ps"

log "Checking https://$DOMAIN"
https_ok=0
for _ in 1 2 3 4 5 6; do
  if curl -fsS --max-time 10 "https://$DOMAIN/api/health" >/dev/null; then
    echo "https://$DOMAIN is up"
    https_ok=1
    break
  fi
  echo "not reachable yet (certificate issuance can take a minute)..."
  sleep 10
done
if [ "$https_ok" = 0 ]; then
  cat >&2 <<EOF

error: the stack is running on the VM, but https://$DOMAIN/api/health did not answer.
Likely causes:
  - DNS: $DOMAIN does not point at the VM's public IP yet (DuckDNS / sslip.io)
  - TCP 80 and 443 are not open in the VCN security list (Oracle console)
  - Caddy has not obtained the certificate yet:
      ssh $TARGET 'cd $APP_DIR && $COMPOSE logs --tail=50 caddy'
Fix it and re-run this script, or retry: curl https://$DOMAIN/api/health
EOF
  exit 1
fi

cat <<EOF

Deployed. Open https://$DOMAIN and enter web.access_code.
Measure CPU latency once (decision rule: README -> Deploying without your PC):
  ssh $TARGET 'cd $APP_DIR && $COMPOSE exec -T models python - < scripts/bench_models.py'
Logs:
  ssh $TARGET 'cd $APP_DIR && $COMPOSE logs -f --tail=100 agent'
EOF
