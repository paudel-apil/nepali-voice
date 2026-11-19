# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project state

Nepali phone/browser voice agent: LiveKit Agents worker + custom Nepali ASR and TTS + Anthropic LLM. **No source code exists yet** — `README.md` is the design spec (architecture, API contract, config, run modes). Currently the repo holds only model artifacts:

- `tts/last.ckpt` — PyTorch Lightning checkpoint of a **Matcha-TTS** model (CFM decoder, `nepali_cleaners` text cleaner, LJSpeech-style data config). Loading it requires a Matcha-TTS install that defines `nepali_cleaners`, and its `sample_rate` hyperparameter determines `TTS_SR`.
- `asr/indicconformer_ne_full_ft.nemo` — intended to be a fine-tuned IndicConformer (NVIDIA NeMo) Nepali ASR model, but **the file on disk is an 8.7 KB SharePoint login-redirect HTML page, not a model**. It must be re-downloaded before ASR can load.

No git repo, venv, `requirements.txt`, tests, or lint config exist yet.

## Architecture (from README)

Two separate processes that talk over HTTP:

1. **Model server** (FastAPI, GPU) — wraps ASR and TTS. Loads models once at startup and runs a warm-up inference.
   - `POST /transcribe?sr=<rate>`: body is raw little-endian int16 mono PCM; resample internally to the ASR rate; returns `{"text": "..."}`.
   - `POST /synthesize`: body `{"text": "..."}`; returns raw int16 mono PCM at `TTS_SR`.
2. **Agent worker** (`agent.py`, CPU, LiveKit Agents) — defines `NepaliSTT` (non-streaming, wrapped in `stt.StreamAdapter` with Silero VAD) and `NepaliTTS` (a `ChunkedStream` per sentence), both HTTP clients of the model server at `MODELS_URL` (default `http://localhost:9000`). Uses `anthropic.LLM`, `turn_detection="vad"` (LiveKit's turn detector doesn't support Nepali), `preemptive_generation=True`, and barge-in. The worker must not depend on torch/NeMo/Matcha.

Invariants:
- `TTS_SR` must be identical in the agent and the model server; a mismatch makes speech fast, slow, or garbled.
- LLM output goes straight to TTS, so the system prompt (`INSTRUCTIONS`) must force short spoken Nepali with no markdown, lists, emojis, or symbols. Normalize numbers and punctuation before synthesis.
- LiveKit Agents' API changes often. Check the installed version's signatures for `stt.STT`, `tts.TTS`, `ChunkedStream`, and `AgentServer` instead of trusting the README snippets.

**Layout:** the README describes a flat `models_server.py`. The user's global backend layout (`app/` with `api/v1/{asr,tts}.py`, `services/`, `ml/registry.py`, `ml/{asr_model,tts_model}.py`, `config.py`) takes precedence for the model server. Keep the LiveKit agent worker as its own entrypoint, outside the FastAPI app.

## Commands (per README)

```bash
pip install -r requirements.txt   # livekit-agents[silero,anthropic] python-dotenv httpx numpy fastapi uvicorn
                                  # model-server env also needs torch, nemo_toolkit, matcha-tts

uvicorn models_server:app --host 0.0.0.0 --port 9000   # model server (adjust module path to app.main:app under the app/ layout)

python agent.py console   # local mic/speakers, no LiveKit needed (use headphones)
python agent.py dev       # connect to LiveKit Cloud with auto-reload (Playground + phone calls)
python agent.py start     # production

# smoke-test TTS
curl -s -X POST localhost:9000/synthesize -H 'Content-Type: application/json' \
  -d '{"text":"नमस्ते, तपाईंलाई कस्तो छ?"}' --output out.pcm && ffplay -f s16le -ar <TTS_SR> -ac 1 out.pcm
```

Secrets go in `.env.local` (`LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `ANTHROPIC_API_KEY`).

## Tooling

`.mcp.json` enables a PyCharm MCP server (`mcp__pycharm__*`) for running code, linting, and inspecting the project's interpreter.
