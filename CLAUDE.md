# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Nepali phone/browser voice agent built from two processes that talk over HTTP:

- **Model server** `app/` (FastAPI, GPU). It wraps a fine-tuned AI4Bharat IndicConformer ASR (`asr/*.nemo`) and a Matcha-TTS checkpoint (`tts/last.ckpt`) plus the HiFi-GAN universal vocoder (`tts/hifigan_univ_v1`). Endpoints: `POST /v1/asr/transcribe?sr=` (int16 mono PCM in, `{"text"}` out), `POST /v1/tts/synthesize` (`{"text"}` in, int16 PCM at `TTS_SR` out, with an `X-Sample-Rate` header), `GET /v1/health`.
- **Agent worker** `agent/` (LiveKit Agents 1.8, CPU). `AgentSession` with Silero VAD, `stt.StreamAdapter(NepaliSTT)`, a Groq LLM (`livekit.plugins.groq`, free tier, default `llama-3.3-70b-versatile`), and `NepaliTTS`, using `turn_detection="vad"` because LiveKit's turn detector has no Nepali. **The agent must never import torch, NeMo or Matcha.** The agent Docker image installs only the `agent` extra.

The layout follows the user's global backend structure (`api/v1`, `services`, `ml/registry.py`). There is no DB, so `db/`, `repositories/` and `alembic/` are intentionally absent.

## Commands

```bash
scripts/setup_vendor.sh                 # clone vendor/ (Matcha-TTS + AI4Bharat NeMo), apply Nepali patch, fetch vocoder
uv sync --all-extras --group dev        # Python 3.11 env (uv python install 3.11 first)
uv run uvicorn app.main:app --port 9000 # model server (~15 s to load + warm up)
scripts/smoke_tts.sh "नमस्ते"            # synthesize -> transcribe back -> play
uv run python -m agent console|dev|start
uv run ruff check . && uv run ruff format --check .
uv run pytest                           # unit tests; no GPU/models (gpu marker deselected by default)
uv run pytest -m gpu                    # real-model TTS->ASR round trip
uv run pytest tests/unit/test_api.py::test_transcribe_resamples_to_model_rate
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
