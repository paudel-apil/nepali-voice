# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Nepali phone/browser voice agent built from two processes that talk over HTTP:

- **Model server** `app/` (FastAPI, GPU). It wraps a fine-tuned AI4Bharat IndicConformer ASR (`asr/*.nemo`) and a Matcha-TTS checkpoint (`tts/last.ckpt`) plus the HiFi-GAN universal vocoder (`tts/hifigan_univ_v1`). Endpoints: `POST /v1/asr/transcribe?sr=` (int16 mono PCM in, `{"text"}` out), `POST /v1/tts/synthesize` (`{"text"}` in, int16 PCM at `TTS_SR` out, with an `X-Sample-Rate` header), `GET /v1/health`.
- **Agent worker** `agent/` (LiveKit Agents 1.8, CPU). `AgentSession` with Silero VAD, `stt.StreamAdapter(NepaliSTT)`, a Groq LLM (`livekit.plugins.groq`, free tier, default `llama-3.3-70b-versatile`), and `NepaliTTS`, using `turn_detection="vad"` because LiveKit's turn detector has no Nepali. **The agent must never import torch, NeMo or Matcha.** The agent Docker image installs only the `agent` extra.
- **Browser frontend** `web/` (FastAPI, CPU, `web` extra; optional third process). Serves the plain HTML/CSS/JS call page in `web/static/` (livekit-client from a pinned CDN version) and issues LiveKit tokens for a fresh room per call at `POST /api/token`, gated by `web.access_code` when set. The page reads `lk.agent.state` and the `lk.transcription` text streams. Settings: `web/config.py` reads the `livekit` and `web` sections. Like the agent, it must never import torch/NeMo/Matcha.

**Deployment without the PC:** `docker/compose.oracle.yml` runs everything on one CPU-only Oracle Always Free arm64 VM: `models` (`Dockerfile.models-cpu`), `agent`, `web` (`Dockerfile.web`) and Caddy for HTTPS (`docker/Caddyfile`, with the site address rendered from `web.public_domain` into the git-ignored `docker/caddy-site.caddy`). `scripts/provision_oracle.sh` prepares the VM once and `scripts/deploy_oracle.sh` rsyncs and starts the stack (README → Deploying without your PC). `docker/docker-compose.yml` is the GPU-box stack.

The layout follows the user's global backend structure (`api/v1`, `services`, `ml/registry.py`). There is no DB, so `db/`, `repositories/` and `alembic/` are intentionally absent.

## How a request flows

- **Model server:** route in `app/api/v1/` → `app/dependencies.py` builds an `AsrService`/`TtsService` per request from the module-global `registry` (and checks `X-API-Key` when `models_api_key` is set) → the service validates input, cleans text or resamples audio, and calls the model in a threadpool → `app/ml/*_model.py`. The lifespan in `app/main.py` runs `registry.load_all` (which also warms up with a TTS→ASR round trip). Until that finishes, `registry.get_*` raise `ModelNotReadyError` (503).
- **Errors:** raise a subclass of `AppError` from `app/core/exceptions.py`. Each subclass sets its status code, and the handler returns `{"error": code, "detail": message}`.
- **Unit tests without models:** `registry.load_all` imports the NeMo/Matcha wrappers lazily. `tests/conftest.py` sets `LOAD_MODELS=false`, and `tests/unit/test_api.py` assigns fake objects that satisfy the `Transcriber`/`Synthesizer` protocols to the registry. Keep heavy imports inside `load_all` and `app/ml/`.
- **Agent:** `agent/worker.py` creates `server` at import time. `prewarm` loads Silero VAD once per process. `entrypoint` runs once per call: it builds the HTTP plugins in `agent/plugins/`, starts the `AgentSession`, greets the caller, and hangs up after `max_call_duration_s`.
- `common/` is imported by both processes, so it may depend only on the base dependencies (`httpx`, `numpy`, `pydantic-settings`).

README.md is the user-facing guide: the step-by-step setup, the API contract, latency notes and troubleshooting.

## Commands

```bash
scripts/setup_vendor.sh                 # clone vendor/ (Matcha-TTS + AI4Bharat NeMo), apply Nepali patch, fetch vocoder
uv sync --extra models --extra cu128 --extra agent --extra web --group dev  # GPU dev env (uv python install 3.11 first)
uv sync --extra models --extra cpu      # CPU-only model server (cpu and cu128 conflict; --all-extras fails)
uv run uvicorn app.main:app --port 9000 # model server (~15 s to load + warm up)
scripts/smoke_tts.sh "नमस्ते"            # synthesize -> transcribe back -> play
uv run python -m agent console|dev|start
uv run python -m web                    # browser call page on web.host:web.port (default 127.0.0.1:8080)
uv run ruff check . && uv run ruff format --check .
uv run pytest                           # unit tests; no GPU/models (gpu marker deselected by default)
uv run pytest -m gpu                    # real-model TTS->ASR round trip
uv run pytest tests/unit/test_api.py::test_transcribe_resamples_to_model_rate
uv run python scripts/bench_models.py   # latency + CPU decision rule (TTS 39 chars <=1.2 s, ASR 3 s <=0.6 s)
sudo bash scripts/provision_oracle.sh   # on a fresh Oracle Ubuntu 24.04 VM, once
scripts/deploy_oracle.sh ubuntu@<vm-ip> # from the dev box: rsync + compose.oracle.yml up + smoke test
```

## Configuration

All config and secrets live in **`application.yml`** at the project root. It is git-ignored; the template is `application.example.yml`. **Don't add `.env` files or `python-dotenv`.**

- `common/yaml_config.py` loads the file for both processes. Each process reads only its own sections and flattens them into its pydantic-settings fields:
  - the agent reads `livekit`, `groq`, `agent` and `shared` (`groq.api_key` becomes `groq_api_key`);
  - the server reads `model_server` and `shared`.
- Precedence: constructor args, then env vars with the same upper-case name, then the YAML file, then defaults.
- Values starting with `YOUR_` are placeholders and count as unset.
- `APP_CONFIG` selects another file. Tests point it at a missing file, so the developer's real config is never read.
- `tests/unit/test_config.py::test_example_file_keys_all_map_to_settings` fails if the template has a key with no matching setting. Add new settings to both the settings class and `application.example.yml`.
- The agent passes the LiveKit credentials explicitly to `AgentServer`. `python -m agent` checks required keys before starting: Groq always, LiveKit for `dev`/`start`.

## Things that are easy to break

- **`vendor/` is git-ignored and must not be pushed.** It holds third-party clones, installed as editable path deps through `[tool.uv.sources]`. The Matcha edits live in the repo as `patches/matcha-nepali.patch`. After changing `vendor/Matcha-TTS`, regenerate it with `(cd vendor/Matcha-TTS && git diff) > patches/matcha-nepali.patch`.
- **The TTS symbol table is fixed by the checkpoint.** It is upstream Matcha's 178 symbols plus `ã ẽ ĩ õ ũ ◌̃` at IDs 178–183, kept as `\u` escapes in `symbols.py` on purpose. Changing the order or the `nepali_cleaners` pipeline (NFC, espeak-ng `ne`, NFC) silently degrades speech without raising errors. This was recovered from Adam state, embedding similarity and a TTS→ASR CER check (README → Models). `tests/unit/test_nepali_cleaners.py` pins it.
- **torch comes from the `cpu` or `cu128` extra, never both.** They are declared as a uv `conflicts` pair with per-extra sources (PyTorch CPU and CUDA 12.8 indexes), so `uv sync --all-extras` fails by design. Always pair `--extra models` with one of them: on its own, NeMo/Lightning pull the PyPI torch plus about 15 NVIDIA CUDA packages. The `torch<2.12` constraints keep both builds on the version validated on the GPU box. The CPU image also carries `triton` (~1 GB on disk), because the NeMo fork requires it unconditionally.
- **espeak-ng 1.52 everywhere.** TTS phonemes come from espeak-ng, so its version is part of the model input. `Dockerfile.models-cpu` uses `python:3.11-slim-trixie` (1.52) and fails the build otherwise; Ubuntu 24.04 ships 1.51.
- **Oracle's Ubuntu images end the iptables `INPUT` chain with a REJECT rule.** Ports 80/443 need ACCEPT rules *before* it, plus ingress rules in the VCN security list. `provision_oracle.sh` edits `/etc/iptables/rules.v4` directly rather than calling `netfilter-persistent save`, which would also persist Docker's own chains.
- **Quote `web.access_code` in YAML.** `1234` parses as an int, and `0123` as octal 83, so `WebSettings` refuses numbers. `deploy_oracle.sh` refuses to deploy without an access code of 8+ characters and a `web.public_domain`.
- **Don't cap the agent container with `cpus:`.** LiveKit's worker measures its load against its cgroup's `cpu.max`, so a quota makes it hit the 0.7 `load_threshold` and refuse calls. `compose.oracle.yml` uses `cpu_shares` (a weight) instead.
- **`TTS_SR` must be 22050 on both sides.** The server checks it against the checkpoint at startup; the agent checks `X-Sample-Rate`.
- **Dependency constraints** (`numpy<2`, `huggingface-hub==0.23.2`, `transformers<4.45`, `lightning<2.6`, `pyarrow<21`, `diffusers==0.25.0`) are required by the NeMo 1.23 fork and Matcha. Keep NumPy as a uv *constraint*, not an *override*: an override makes uv ignore other packages' NumPy requirements and install NumPy-2-only wheels.
- **The ASR fork's `transcribe()` only accepts file paths**, so `app/ml/asr_model.py` writes a temp WAV to `/dev/shm`. RNNT returns `(best, all)` tuples.
- **Anything blocking runs off the event loop.** Resampling and GPU inference go through `run_in_threadpool`. Each model holds a lock, so requests are serialized per model.
- **espeak-ng is not thread-safe.** Matcha's module-global phonemizer is guarded by `_PHONEMIZER_LOCK` in `app/ml/tts_model.py`. Without the lock, concurrent TTS requests produce each other's speech; this was reproduced on the real server.
- **ASR input is bounded.** Only standard sample rates are accepted (`SUPPORTED_SAMPLE_RATES`), because resampling between coprime rates builds huge filters. Bodies are capped at `asr_max_audio_seconds`, and the cap is enforced while streaming.
- **Agent timeouts come from `AgentSession(conn_options=build_conn_options(...))`.** The plugins use `conn_options.timeout` per request; don't add plugin-level timeouts.
- **`NepaliTTS` must always emit some audio.** LiveKit treats a synthesis with no frames as an error and retries it. Unspeakable text and empty server responses therefore become 50 ms of silence.
- **Close the plugins.** `AgentSession` doesn't close the plugins it's given; the worker closes them in a shutdown callback (`close_on_shutdown`).
- **LiveKit Agents' API changes quickly.** Check the installed version in `.venv/lib/python3.11/site-packages/livekit/agents/` before changing plugins: `stt.STT._recognize_impl`, `tts.ChunkedStream._run(output_emitter)`, `AgentServer.rtc_session`, and `turn_handling`. For example, `AudioFrame.remix_and_resample` does not exist in 1.8.
- **LLM output is spoken.** Keep `agent/prompts.py` asking for short plain Nepali sentences. `app/services/text.py` strips markdown, links and emoji server-side as a safety net.
- The LLM is built in `agent/worker.py::build_llm()` from the `groq` section. `reasoning_effort` is only sent when configured, because non-reasoning models don't support it.

## Tooling

`.mcp.json` (git-ignored, machine-specific port) enables a PyCharm MCP server (`mcp__pycharm__*`).
