# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Nepali phone/browser voice agent built from three processes (the third is optional). They talk over HTTP and LiveKit:

- **Model server** `app/` (FastAPI, GPU). It wraps a fine-tuned AI4Bharat IndicConformer ASR (`asr/*.nemo`), a Matcha-TTS checkpoint (`tts/last.ckpt`) and the HiFi-GAN universal vocoder (`tts/hifigan_univ_v1`). Endpoints:
  - `POST /v1/asr/transcribe?sr=`: int16 mono PCM in, `{"text"}` out.
  - `POST /v1/tts/synthesize`: `{"text", "voice"?}` in (`voice` is `female`/`male`), int16 PCM at `TTS_SR` out, plus an `X-Sample-Rate` header.
  - `GET /v1/health`.
- **Agent worker** `agent/` (LiveKit Agents 1.8, CPU). An `AgentSession` with Silero VAD, `stt.StreamAdapter(NepaliSTT)`, a Groq LLM (default `llama-3.3-70b-versatile`) and `NepaliTTS`. It uses `turn_detection="vad"` because LiveKit's turn detector has no Nepali.
- **Call page** `web/` (FastAPI, CPU, optional). Serves the plain HTML/CSS/JS in `web/static/` and issues a LiveKit token for a fresh room per call at `POST /api/token`. Tokens are gated by `web.access_code` when it is set.

**`agent/` and `web/` must never import torch, NeMo or Matcha.** Their Docker images install only their own extra.

Deployment: `docker/docker-compose.yml` is the GPU-box stack. The live deployment is the same Oracle stack on an on-demand AWS EC2 VM: `wake/lambda_function.py` (a Lambda deployed from CloudShell by `scripts/deploy_wake.sh`) starts it and waits for the call page's `/api/ready`, and `scripts/idle_stop.sh` powers it off when idle (README → On-demand on AWS EC2). `docker/compose.oracle.yml` runs everything, plus Caddy, on one CPU-only Oracle Always Free arm64 VM. The provision and deploy scripts, firewall and Caddy details are covered in README → Deploying without your PC.

The layout follows the user's global backend structure. There is no DB, so `db/`, `repositories/` and `alembic/` are intentionally absent.

## How a request flows

- **Model server:** route in `app/api/v1/` → `app/dependencies.py` builds an `AsrService`/`TtsService` from the module-global `registry` and checks `X-API-Key` when `models_api_key` is set → the service validates and cleans the input, then calls the model in a threadpool → `app/ml/*_model.py`. The lifespan runs `registry.load_all`, which includes a TTS→ASR warm-up. Until that finishes, `registry.get_*` raises `ModelNotReadyError` (503).
- **Errors:** raise a subclass of `AppError` (`app/core/exceptions.py`). The handler returns `{"error": code, "detail": message}`.
- **Tests without models:** `tests/conftest.py` sets `LOAD_MODELS=false`, and `tests/unit/test_api.py` puts fakes that satisfy the `Transcriber`/`Synthesizer` protocols into the registry. Keep heavy imports inside `load_all` and `app/ml/`.
- **Agent:** `agent/worker.py` creates `server` at import time. `prewarm` loads Silero VAD once per process. `entrypoint` runs once per call: it builds the plugins, starts the session, greets the caller and hangs up after `max_call_duration_s`.
- **Voice selection** goes through `common/voices.py` (`Voice`, `SPEAKER_IDS`, `VOICE_ATTRIBUTE`):
  - The call page sends `voice` to `/api/token`, and `web/main.py` puts it in the token as a participant attribute.
  - Mid-call changes use `setAttributes`, which needs the `can_update_own_metadata` grant.
  - `NepaliTTS` calls `worker.caller_voice` before every sentence.
  - The server maps the voice to a speaker ID and a speed (`tts_*_speed`, applied as `length_scale = 1/speed`).
  - Phone callers have no attribute, so they get `model_server.tts_voice`.
- `common/` is imported by all three processes, so it may depend only on `httpx`, `numpy` and `pydantic-settings`.

README.md is the user-facing guide (setup, API contract, latency, deployment, troubleshooting). `docs/research/` records the hosting and telephony research behind past decisions.

## Commands

```bash
scripts/setup_vendor.sh                 # clone vendor/ (Matcha-TTS + AI4Bharat NeMo), apply Nepali patch, fetch vocoder
uv sync --extra models --extra cu128 --extra agent --extra web --group dev  # GPU dev env (uv python install 3.11 first)
uv sync --extra models --extra cpu      # CPU-only model server
uv run uvicorn app.main:app --port 9000 # model server (~15 s to load + warm up)
scripts/smoke_tts.sh "नमस्ते"            # synthesize -> transcribe back -> play
uv run python -m agent console|dev|start
uv run python -m web                    # call page, default 127.0.0.1:8080
uv run ruff check . && uv run ruff format --check .
uv run pytest                           # unit tests; no GPU/models (gpu marker deselected by default)
uv run pytest -m gpu                    # real-model TTS->ASR round trip
uv run pytest tests/unit/test_api.py::test_transcribe_resamples_to_model_rate
uv run python scripts/bench_models.py   # latency + CPU decision rule (TTS 39 chars <=1.2 s, ASR 3 s <=0.6 s)
scripts/deploy_oracle.sh ubuntu@<vm-ip> # rsync + compose.oracle.yml up + smoke test
```

## Configuration

All config and secrets live in **`application.yml`** (git-ignored; template `application.example.yml`). **Don't add `.env` files or `python-dotenv`.**

- `common/yaml_config.py` flattens each process's own sections into its pydantic-settings fields, so `groq.api_key` becomes `groq_api_key`:
  - agent: `livekit`, `groq`, `agent`, `shared`;
  - server: `model_server`, `shared`;
  - web: `livekit`, `web`.
- Precedence: constructor args > upper-case env vars > YAML > defaults. Values starting with `YOUR_` count as unset.
- `APP_CONFIG` selects another file. Tests point it at a missing file.
- `test_config.py::test_example_file_keys_all_map_to_settings` fails if a template key has no matching setting. Add new settings to both places.
- **Quote `web.access_code`.** YAML reads `1234` as an int and `0123` as octal 83, so `WebSettings` refuses numbers.

## Things that are easy to break

- **`vendor/` is git-ignored and must not be pushed.** It holds editable path deps (`[tool.uv.sources]`). After editing `vendor/Matcha-TTS`, regenerate the patch with `(cd vendor/Matcha-TTS && git diff) > patches/matcha-nepali.patch`.
- **The TTS symbol table is fixed by the checkpoint.** It is upstream Matcha's 178 symbols plus `ã ẽ ĩ õ ũ ◌̃` at IDs 178–183, written as `\u` escapes on purpose. Changing the order or the `nepali_cleaners` pipeline (NFC, espeak-ng `ne`, NFC) silently degrades speech. `test_nepali_cleaners.py` pins it.
- **Speaker IDs are fixed by the checkpoint:** 0 is female and 1 is male. `load_all` refuses to start if `SPEAKER_IDS` names a speaker the checkpoint lacks. Test fakes must accept `speaker_id`/`length_scale`.
- **torch comes from the `cpu` or `cu128` extra, never both.** They are a uv `conflicts` pair, so `--all-extras` fails by design. Always pair `--extra models` with one of them; on its own it pulls PyPI torch plus about 15 CUDA packages.
- **espeak-ng 1.52 everywhere.** Its version is part of the TTS model input. `Dockerfile.models-cpu` uses `python:3.11-slim-trixie` and fails the build on any other version; Ubuntu 24.04 ships 1.51.
- **espeak-ng is not thread-safe.** `_PHONEMIZER_LOCK` in `app/ml/tts_model.py` guards it. Without the lock, concurrent requests produce each other's speech.
- **Dependency constraints** (`numpy<2`, `huggingface-hub==0.23.2`, `transformers<4.45`, `lightning<2.6`, `pyarrow<21`, `diffusers==0.25.0`) are needed by the NeMo 1.23 fork and Matcha. Keep NumPy as a uv *constraint*, not an *override*.
- **`TTS_SR` must be 22050 on both sides.** The server checks it against the checkpoint; the agent checks `X-Sample-Rate`.
- **The ASR fork's `transcribe()` only takes file paths** (temp WAV in `/dev/shm`). RNNT returns `(best, all)` tuples.
- **Blocking work runs in `run_in_threadpool`.** Each model holds a lock, so requests are serialized per model.
- **ASR input is bounded:** only `SUPPORTED_SAMPLE_RATES` are accepted (coprime resampling builds huge filters), and `asr_max_audio_seconds` is enforced while streaming.
- **Agent timeouts come from `AgentSession(conn_options=build_conn_options(...))`.** Don't add plugin-level timeouts.
- **`NepaliTTS` must always emit audio.** LiveKit retries a synthesis that produced no frames, so empty results become 50 ms of silence.
- **Close the plugins.** `AgentSession` doesn't close them; `close_on_shutdown` in the worker does.
- **Don't cap the agent container with `cpus:`.** LiveKit then refuses calls; use `cpu_shares` (README → Deploying without your PC).
- **LiveKit Agents' API changes quickly.** Check the installed version in `.venv/lib/python3.11/site-packages/livekit/agents/` before changing plugins. For example, `AudioFrame.remix_and_resample` does not exist in 1.8.
- **LLM output is spoken.** Keep `agent/prompts.py` asking for short plain Nepali sentences. `app/services/text.py` strips markdown, links and emoji as a safety net. `build_llm()` sends `reasoning_effort` only when it is configured.

## Tooling

`.mcp.json` (git-ignored) enables a PyCharm MCP server (`mcp__pycharm__*`).
