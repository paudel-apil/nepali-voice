"""Measure model-server latency and say whether CPU-only hosting is fast enough.

    uv run python scripts/bench_models.py [--runs 6]
    # On the Oracle VM (the models port is not published; run it inside the container):
    docker compose -f docker/compose.oracle.yml exec -T models python - < scripts/bench_models.py

Server URL and API key come from application.yml (agent.models_url, shared.models_api_key);
MODELS_URL / MODELS_API_KEY environment variables override them, as in scripts/smoke_tts.sh.
Only needs the base dependencies (httpx, numpy).

Decision rule (docs/research/deployment.md, section 2): CPU-only is OK when the median TTS time
for the 39-character sentence is at most 1.2 s and the median ASR time for a 3 s clip is at most
0.6 s. Otherwise replies feel sluggish; move the model server to a GPU.
Exit status: 0 = CPU OK, 3 = too slow, 1 = error.
"""

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

import httpx
import numpy as np

# `python scripts/bench_models.py` puts scripts/ on sys.path; piped via stdin, cwd is the root.
ROOT = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(ROOT))

from common.yaml_config import config_path, load_sections  # noqa: E402

SENTENCES = [
    "नमस्ते, म तपाईंलाई के सहयोग गर्न सक्छु?",  # 39 chars: the decision-rule sentence
    "तपाईंको प्रश्नको लागि धन्यवाद, म छोटकरीमा भन्छु।",  # 48 chars
    "आज काठमाडौंको मौसम अलि चिसो छ, त्यसैले न्यानो लुगा लगाएर बाहिर जानुहोस्।",  # 72 chars
]
ASR_CLIP_SECONDS = 3.0
TTS_LIMIT_S = 1.2
ASR_LIMIT_S = 0.6


def server_settings() -> tuple[str, str]:
    cfg = load_sections(config_path(), {"agent": "", "shared": ""})
    url = os.environ.get("MODELS_URL") or cfg.get("models_url") or "http://localhost:9000"
    key = os.environ.get("MODELS_API_KEY") or cfg.get("models_api_key") or ""
    return str(url).rstrip("/"), str(key)


def resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Linear interpolation: crude, but enough to build a test clip with base deps only."""
    n = round(len(audio) * dst / src)
    return np.interp(np.arange(n) * src / dst, np.arange(len(audio)), audio).astype(np.float32)


def timed(fn) -> tuple[float, httpx.Response]:
    t0 = time.perf_counter()
    r = fn()
    r.raise_for_status()
    return time.perf_counter() - t0, r


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--runs", type=int, default=6, help="timed requests per row (default 6)")
    args = parser.parse_args()

    url, key = server_settings()
    headers = {"X-API-Key": key} if key else {}
    client = httpx.Client(base_url=url, headers=headers, timeout=120)
    print(f"model server: {url}  ({args.runs} runs per row, after 1 warm-up request)")

    def tts(text: str) -> httpx.Response:
        return client.post("/v1/tts/synthesize", json={"text": text})

    try:
        timed(lambda: tts(SENTENCES[0]))  # warm-up
        rows: dict[str, list[float]] = {}
        tts_39: list[float] = []
        for text in SENTENCES:
            times = []
            for _ in range(args.runs):
                dt, r = timed(lambda t=text: tts(t))
                times.append(dt)
            sr = int(r.headers["x-sample-rate"])
            seconds = len(r.content) / 2 / sr
            rows[f"TTS {len(text)} chars -> {seconds:.2f} s audio"] = times
            if text is SENTENCES[0]:
                tts_39 = times

        # A 3 s ASR clip made from TTS output, sent at 16 kHz and at 48 kHz (browser/WebRTC).
        _, r = timed(lambda: tts(SENTENCES[2]))
        speech = np.frombuffer(r.content, dtype=np.int16).astype(np.float32) / 32768
        clip16 = resample(speech, int(r.headers["x-sample-rate"]), 16000)
        need = int(ASR_CLIP_SECONDS * 16000)
        clip16 = np.pad(clip16, (0, max(0, need - len(clip16))))[:need]
        asr_medians = []
        transcript = ""
        for rate in (16000, 48000):
            clip = clip16 if rate == 16000 else resample(clip16, 16000, rate)
            pcm = (np.clip(clip, -1, 1) * 32767).astype(np.int16).tobytes()
            times = []
            for _ in range(args.runs):
                dt, r = timed(
                    lambda b=pcm, s=rate: client.post(f"/v1/asr/transcribe?sr={s}", content=b)
                )
                times.append(dt)
            transcript = r.json()["text"]
            rows[f"ASR {ASR_CLIP_SECONDS:.0f} s clip @ {rate // 1000} kHz"] = times
            asr_medians.append(statistics.median(times))
    except httpx.HTTPError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    for name, times in rows.items():
        print(
            f"{name:34s} median {statistics.median(times) * 1000:6.0f} ms"
            f"   min {min(times) * 1000:6.0f}   max {max(times) * 1000:6.0f}"
        )
    print(f"ASR transcript: {transcript}")

    tts_med, asr_med = statistics.median(tts_39), max(asr_medians)
    ok = tts_med <= TTS_LIMIT_S and asr_med <= ASR_LIMIT_S
    print(
        f"\nDecision rule: TTS 39 chars median {tts_med:.2f} s (limit {TTS_LIMIT_S} s), "
        f"ASR 3 s median {asr_med:.2f} s (limit {ASR_LIMIT_S} s)"
    )
    if ok:
        print("Verdict: CPU OK. This host is fast enough for the model server.")
        return 0
    print("Verdict: TOO SLOW for CPU-only. Replies will feel sluggish; use a GPU model server.")
    return 3


if __name__ == "__main__":
    sys.exit(main())
