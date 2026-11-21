#!/usr/bin/env bash
# Recreate vendor/ (git-ignored) and fetch the vocoder. Run from anywhere; idempotent.
#   - Matcha-TTS (upstream) + patches/matcha-nepali.patch (Nepali cleaner + 6 extra symbols)
#   - AI4Bharat NeMo fork, branch nemo-v2 (multilingual IndicConformer with language_id)
#   - HiFi-GAN universal vocoder -> tts/hifigan_univ_v1
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENDOR="$ROOT/vendor"
mkdir -p "$VENDOR"

# Pinned to the commits this project was developed and tested against.
MATCHA_URL="https://github.com/shivammehta25/Matcha-TTS.git"
MATCHA_COMMIT="bd4d90d93214b37f7a159cf205ae85762c2c10aa"
NEMO_URL="https://github.com/AI4Bharat/NeMo.git"
NEMO_BRANCH="nemo-v2"
NEMO_COMMIT="8dce88cf8e94963e2033c3137f7b9993b51db88a"
VOCODER_URL="https://github.com/shivammehta25/Matcha-TTS-checkpoints/releases/download/v1.0/g_02500000"

clone_at() {  # url dir commit [branch]
  local url=$1 dir=$2 commit=$3 branch=${4:-}
  if [ ! -d "$dir/.git" ]; then
    git clone ${branch:+-b "$branch"} "$url" "$dir"
  fi
  git -C "$dir" fetch --quiet origin "$commit" 2>/dev/null || true
  git -C "$dir" checkout --quiet "$commit"
}

echo "==> Matcha-TTS"
clone_at "$MATCHA_URL" "$VENDOR/Matcha-TTS" "$MATCHA_COMMIT"
if git -C "$VENDOR/Matcha-TTS" apply --check "$ROOT/patches/matcha-nepali.patch" 2>/dev/null; then
  git -C "$VENDOR/Matcha-TTS" apply "$ROOT/patches/matcha-nepali.patch"
  echo "    applied patches/matcha-nepali.patch"
elif git -C "$VENDOR/Matcha-TTS" apply --reverse --check "$ROOT/patches/matcha-nepali.patch" 2>/dev/null; then
  echo "    Nepali patch already applied"
else
  echo "    ERROR: patches/matcha-nepali.patch does not apply cleanly" >&2
  exit 1
fi

echo "==> AI4Bharat NeMo ($NEMO_BRANCH)"
clone_at "$NEMO_URL" "$VENDOR/NeMo" "$NEMO_COMMIT" "$NEMO_BRANCH"

echo "==> HiFi-GAN universal vocoder"
if [ ! -s "$ROOT/tts/hifigan_univ_v1" ]; then
  mkdir -p "$ROOT/tts"
  curl -fL --retry 3 -o "$ROOT/tts/hifigan_univ_v1" "$VOCODER_URL"
else
  echo "    already present"
fi

command -v espeak-ng >/dev/null || echo "WARNING: espeak-ng not found; install it (dnf/apt install espeak-ng) for the TTS phonemizer" >&2
echo "Done. Next: uv sync --extra models --extra cu128 --extra agent --extra web --group dev"
echo "      (no NVIDIA GPU: use --extra cpu instead of --extra cu128)"
