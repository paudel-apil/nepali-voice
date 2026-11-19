# Nepali Voice Agent

Call a phone number and have a natural spoken conversation in Nepali with an LLM.

This project connects a custom Nepali ASR model and a custom Nepali TTS model to Claude through [LiveKit Agents](https://docs.livekit.io/agents/), and exposes the result over a LiveKit phone number (SIP), a browser, or your local microphone.

```
 Caller's phone
       │  (PSTN)
       ▼
 LiveKit phone number ──► SIP dispatch rule ──► room "call-xxxx"
                                                     │
                                                     ▼
                                  Agent worker (python -m agent, CPU)
                                   ┌──────────────────────────────────────┐
   caller audio ─────────────────► │ Silero VAD                           │
                                   │   └► NepaliSTT ──HTTP──► /v1/asr/... │
                                   │ Claude (Anthropic, streaming)        │
   caller hears ◄───────────────── │ NepaliTTS ──HTTP──► /v1/tts/...      │
                                   └──────────────────────────────────────┘
                                                     │
                                  Model server (FastAPI, app/, GPU)
                                  IndicConformer ASR · Matcha-TTS + HiFi-GAN
```

---

## Table of contents

1. [Features](#features)
2. [How it works](#how-it-works)
3. [Models](#models)
4. [Project structure](#project-structure)
5. [Prerequisites](#prerequisites)
6. [Installation](#installation)
7. [Configuration](#configuration)
8. [Model server API contract](#model-server-api-contract)
9. [Running](#running)
10. [Testing](#testing)
11. [Connecting a phone number](#connecting-a-phone-number)
12. [Customization](#customization)
13. [Latency](#latency)
14. [Deployment](#deployment)
15. [Troubleshooting](#troubleshooting)
16. [Known limitations](#known-limitations)
17. [Roadmap](#roadmap)
18. [Privacy, consent, and safety](#privacy-consent-and-safety)
19. [Cost notes](#cost-notes)
20. [License](#license)

---

## Features

- Spoken Nepali conversation over a real phone number, a browser, or the local console.
- Fine-tuned Nepali ASR (IndicConformer, NeMo) and Nepali TTS (Matcha-TTS + HiFi-GAN), served over HTTP.
- Streaming LLM output split into sentences, so speech starts before the full reply is written.
- Barge-in: the caller can interrupt, and the agent stops speaking.
- Speculative response generation (`preemptive_generation`) to hide LLM latency.
- Models run in a separate service, so the agent worker stays light (no torch) and models can live on a GPU machine.
- Same agent code serves phone, web, and mobile clients.

## How it works

1. **Call arrives.** The caller dials the LiveKit number. A dispatch rule places the call in a new room and the agent worker joins it automatically.
2. **Voice activity detection.** Silero VAD finds where the caller starts and stops speaking.
3. **ASR.** `NepaliSTT` (`agent/plugins/nepali_stt.py`) wraps the ASR as a LiveKit STT plugin. It is non-streaming, so it is wrapped in `stt.StreamAdapter`, which uses the VAD to cut audio into utterances and sends each one to `POST /v1/asr/transcribe`.
4. **LLM.** The transcript goes to Claude with a spoken-style system prompt (`agent/prompts.py`). Tokens stream back.
5. **TTS.** `NepaliTTS` (`agent/plugins/nepali_tts.py`) wraps the TTS as a LiveKit TTS plugin. LiveKit splits the streaming LLM text into sentences and calls `POST /v1/tts/synthesize` for each one, then plays the audio into the room.
6. **Interruptions.** If the caller speaks while the agent is talking, LiveKit cancels the current speech and listens.

## Models

| | File | Details |
|---|---|---|
| ASR | `asr/indicconformer_ne_full_ft.nemo` | AI4Bharat multilingual IndicConformer (hybrid RNNT/CTC, per-language heads), fine-tuned on Nepali. 16 kHz. Needs AI4Bharat's NeMo fork (`language_id="ne"`). |
| TTS | `tts/last.ckpt` | Matcha-TTS, 2 speakers, 80 mels, **22050 Hz**, espeak-ng Nepali phoneme input. |
| Vocoder | `tts/hifigan_univ_v1` | Stock Matcha HiFi-GAN universal vocoder (downloaded by `scripts/setup_vendor.sh`). |

Model files are **not** in git (too large). Put them at the paths above or point the `*_PATH` env vars elsewhere.

### TTS text frontend (Nepali patch to Matcha-TTS)

The TTS checkpoint was trained with upstream Matcha-TTS plus a `nepali_cleaners` function and 6 extra symbols. Neither is upstream, so this repo carries them as `patches/matcha-nepali.patch`, applied by `scripts/setup_vendor.sh`:

- `nepali_cleaners`: NFC-normalise, map `।`/`॥` to `.`, ASCII digits to Devanagari digits (espeak reads ASCII digits in English), phonemize with espeak-ng `ne` (stress + punctuation kept), NFC-normalise the phonemes, drop symbols without an embedding.
- Symbols 178–183 are `ã ẽ ĩ õ ũ` and a bare combining tilde `◌̃`. These are the only characters NFC-normalised espeak `ne` output produces outside Matcha's 178-symbol table.

How the order was recovered, since the checkpoint doesn't store the table:

1. **Which IDs were used.** The checkpoint's Adam state has non-zero `exp_avg_sq` only for token IDs seen in training. Those are the upstream table plus all 6 extra IDs.
2. **Which vowel each extra ID is.** The trained embeddings at 178–182 are closest to `a e i o u` respectively.
3. **End-to-end check.** TTS→ASR character error rate on nasal-heavy sentences is 0.11 with this order, against 0.21–0.25 with shuffled orders.

`tests/unit/test_nepali_cleaners.py` pins the table.

## Project structure

```
.
├── app/                    # Model server (FastAPI, GPU)
│   ├── main.py             #   app factory; lifespan loads + warms up both models
│   ├── config.py           #   pydantic-settings (env / .env.local)
│   ├── dependencies.py     #   service providers, optional X-API-Key check
│   ├── api/v1/             #   /v1/asr/transcribe, /v1/tts/synthesize, /v1/health
│   ├── services/           #   PCM/resampling, speech-safe text, ASR/TTS orchestration
│   └── ml/                 #   NeMo + Matcha wrappers and the load-once registry
├── agent/                  # LiveKit agent worker (CPU, no torch)
│   ├── worker.py           #   AgentSession: VAD, STT, Claude, TTS, turn handling, call limit
│   ├── prompts.py          #   system prompt (persona, spoken style) and greeting
│   └── plugins/            #   NepaliSTT, NepaliTTS, Claude LLM with fixed effort
├── patches/matcha-nepali.patch
├── scripts/                # setup_vendor.sh, smoke_tts.sh
├── tests/{unit,integration}/
├── docker/                 # Dockerfile.models, Dockerfile.agent, docker-compose.yml
├── vendor/                 # git-ignored: Matcha-TTS + AI4Bharat NeMo checkouts
├── asr/, tts/              # git-ignored model files
└── pyproject.toml          # uv project; extras: agent, models
```

## Prerequisites

- Linux with an NVIDIA GPU for the model server (developed on an RTX 5060 Ti / CUDA 12.8). The agent worker runs on CPU.
- [uv](https://docs.astral.sh/uv/). It installs Python 3.11, which the project requires because NeMo 1.23 and Matcha don't support newer versions.
- `espeak-ng` (TTS phonemizer) and `git`. `ffmpeg` is optional and only used for playback in the smoke script.
- A [LiveKit Cloud](https://cloud.livekit.io) project (or a self-hosted LiveKit server with SIP).
- An Anthropic API key.
- Optional: the LiveKit CLI (`lk`) for SIP trunks and dispatch rules.

## Installation

```bash
git clone https://github.com/paudel-apil/nepali-voice.git && cd nepali-voice

# 1. Model files (not in git)
#    asr/indicconformer_ne_full_ft.nemo   tts/last.ckpt

# 2. Clone Matcha-TTS + AI4Bharat NeMo into vendor/, apply the Nepali patch, fetch the vocoder
scripts/setup_vendor.sh

# 3. Python env (Python 3.11, torch cu128, NeMo, Matcha, LiveKit)
uv python install 3.11
uv sync --all-extras --group dev

# Agent-only machine (no GPU packages, no vendor/ needed):
#   uv sync --frozen --extra agent
```

Dependency pins in `pyproject.toml` (all needed by the 2024-era NeMo fork and Matcha): `numpy<2`, `huggingface-hub==0.23.2`, `transformers<4.45`, `lightning<2.6`, `pyarrow<21`, `diffusers==0.25.0`. Matcha's demo and training-only dependencies (gradio, notebook, …) are disabled through uv overrides.

## Configuration

Copy `.env.example` to `.env.local` (git-ignored). Both processes read it.

| Setting | Used by | Description |
|---|---|---|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | agent | LiveKit project credentials. |
| `ANTHROPIC_API_KEY` | agent | Used by the Claude LLM plugin. |
| `MODELS_URL` | agent | Model server base URL. Default `http://localhost:9000`. |
| `TTS_SR` | both | TTS output sample rate, **22050**. Must be the same on both sides; the server refuses to start if it doesn't match the checkpoint, and the agent rejects audio whose `X-Sample-Rate` differs. |
| `MODELS_API_KEY` | both | Optional shared secret. When set, the server requires `X-API-Key` on `/v1/asr` and `/v1/tts`. |
| `LLM_MODEL`, `LLM_EFFORT` | agent | Default `claude-opus-5-5` at effort `low` (current Claude models always think; low effort keeps time-to-first-word down). |
| `MIN_ENDPOINTING_DELAY`, `MAX_ENDPOINTING_DELAY` | agent | Silence (s) before a turn ends. Default 0.6 / 3.0. |
| `MAX_CALL_DURATION_S` | agent | Hard cap per call. Default 900. |
| `ASR_DECODER` | server | `rnnt` (default, more accurate) or `ctc` (faster). |
| `TTS_SPEAKER_ID` | server | 0 (default) or 1. |
| `TTS_N_TIMESTEPS`, `TTS_TEMPERATURE`, `TTS_LENGTH_SCALE` | server | Matcha sampling: ODE steps (10), noise (0.667), speaking rate (>1 slower). |
| `DEVICE` | server | `cuda` (default) or `cpu`. |

## Model server API contract

### `POST /v1/asr/transcribe?sr=<sample_rate>`

- **Body:** raw little-endian 16-bit mono PCM (`application/octet-stream`).
- **`sr`:** sample rate of the body (e.g. 16000, 22050, 48000). The server resamples to 16 kHz.
- **Response:** `{"text": "<Nepali transcript>"}`. Clips shorter than 0.15 s return `""`.

### `POST /v1/tts/synthesize`

- **Body:** `{"text": "<Nepali text>"}` (one sentence is ideal; max 600 characters). Markdown, links, emoji and symbols are stripped first; text with nothing speakable returns an empty body.
- **Response:** raw 16-bit mono PCM at `TTS_SR`, with an `X-Sample-Rate` header.

### `GET /v1/health`

`200 {"status": "ready"}` once both models are loaded and warmed up, `503 {"status": "loading"}` before that.

Errors are JSON: `{"error": "bad_audio" | "bad_text" | "model_not_ready", "detail": "..."}`.

## Running

**Terminal 1: model server** (loads both models and warms them up in about 15 s)

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 9000
scripts/smoke_tts.sh "नमस्ते, तपाईंलाई कस्तो छ?"   # synthesize, transcribe back, play
```

**Terminal 2: agent**

| Command | What it does |
|---|---|
| `uv run python -m agent console` | Talk through your laptop mic and speakers. No LiveKit server or phone needed. Use headphones. |
| `uv run python -m agent dev` | Connects to LiveKit Cloud with auto-reload. Use this for the Agents Playground and real phone calls. |
| `uv run python -m agent start` | Production mode. |

Recommended order for the first run: `console`, then `dev` with the LiveKit Agents Playground, then a phone number.

## Testing

```bash
uv run ruff check . && uv run ruff format --check .
uv run pytest                      # unit tests: no GPU, no model files (fakes + respx mocks)
uv run pytest -m gpu               # real models on the GPU: TTS→ASR round trip, mean CER < 15%
uv run pytest tests/unit/test_api.py::test_synthesize_returns_pcm_at_tts_sr   # a single test
```

For conversation-level testing, keep 20 to 30 scripted calls covering short answers, long pauses mid-sentence, interruptions, "हो" and "अँ" acknowledgments, English words mixed into Nepali, numbers, and noisy environments. Phone audio (narrowband, compressed) is much harder for ASR than studio audio, so test real calls early.

| Metric | Target |
|---|---|
| End of speech to first audio | under 1.2 s (median), under 2 s (p95) |
| False cut-offs (agent talks while user still speaking) | under 5% of turns |
| Interrupt stop time | under 300 ms |
| ASR word error rate on call-quality audio | track against your studio WER |

## Connecting a phone number

1. In the LiveKit dashboard, open **Telephony → Phone Numbers → Buy number**. Check which countries and number types your plan offers.
2. Create a **dispatch rule** for that number. Use an "individual" rule so each call gets its own room (for example with the prefix `call-`). The worker registers without an agent name, so it is dispatched to new rooms automatically.
3. Keep `uv run python -m agent dev` (or `start`) running.
4. Dial the number.

Notes:

- If the number is outside Nepal, the caller pays international rates. For demos, use a SIP softphone or the browser Playground.
- Trial or free-tier telephony may limit who can call or how many minutes you get.
- CLI alternative for dispatch rules: `lk sip dispatch create <rule.json>`.
- To behave differently per caller, read the SIP participant attributes (such as `sip.phoneNumber`) in `agent/worker.py`'s entrypoint.

## Customization

### Persona and speaking style

Edit `INSTRUCTIONS` in `agent/prompts.py`. It already asks for 1 to 3 short sentences, no markdown, lists, emoji or symbols, and numbers written as words. The model server also strips markdown and symbols before synthesis as a safety net (`app/services/text.py`).

### Greeting

The greeting is `session.generate_reply(instructions=GREETING_INSTRUCTIONS)` at the end of the entrypoint. Replace it with `session.say("<fixed Nepali text>")` for a fixed greeting with no LLM latency.

### Different LLM

Set `LLM_MODEL` (e.g. a faster Claude model) or swap `VoiceClaudeLLM` in `agent/worker.py` for another LiveKit LLM plugin. Test its Nepali quality first; small, fast models often write worse Nepali.

### Tools (function calling)

Add tools to the `Agent` (see the LiveKit Agents docs on `function_tool`). Say a short filler while a slow tool runs, and require spoken confirmation before any action with side effects.

### Turn-taking

LiveKit's turn-detection model does not cover Nepali, so this project uses VAD endpointing (`turn_detection="vad"`). To improve it:

- Raise `MIN_ENDPOINTING_DELAY` if people get cut off mid-thought; lower it if replies feel slow.
- Make the delay adaptive using the transcript so far. Nepali is verb-final, so a transcript ending in a verb form (`छ`, `हो`, `थियो`) is likely complete, while one ending in a connector or postposition (`र`, `तर`, `को`, `मा`) is not.
- Longer term, train a small Nepali complete/incomplete text classifier.

## Latency

Measured on an RTX 5060 Ti with warm models, through the agent plugins against the running server:

| Stage | Measured |
|---|---|
| TTS, one sentence (2–3.6 s of audio) | 60–100 ms |
| ASR, one utterance (2–3.6 s at 48 kHz, RNNT) | 45–110 ms |

The models are not the bottleneck, so per-turn latency is dominated by:

| Stage | Fix |
|---|---|
| Endpointing delay | Tune `MIN_ENDPOINTING_DELAY`; adaptive endpointing. |
| LLM first token | `LLM_EFFORT=low`, short spoken answers, `preemptive_generation` (on), or a faster model via `LLM_MODEL`. |
| Network | Run the model server close to the agent worker (same machine or region). |

## Deployment

The worker opens an outbound connection to LiveKit, so it needs no public IP or tunnel.

- **Containers:** `docker compose -f docker/docker-compose.yml up --build` builds a GPU model server (`docker/Dockerfile.models`, needs the NVIDIA container toolkit and `vendor/` from `scripts/setup_vendor.sh`) and a CPU agent (`docker/Dockerfile.agent`, installs only the `agent` extra from `uv.lock`). Model files are mounted read-only from `asr/` and `tts/`.
- **Model server:** don't expose it to the internet. Keep it on a private network (the compose file doesn't publish its port), or set `MODELS_API_KEY` and put TLS in front.
- **Scaling:** each call is one agent job. GPU inference is serialized per model inside one server process, so measure concurrent calls before sharing the number widely; add server replicas behind a load balancer when needed.
- **Secrets:** use your platform's secret store instead of `.env.local` in production.
- **Safety limits:** calls are capped at `MAX_CALL_DURATION_S`.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Server fails at startup: "checkpoint expects 184 symbols" | The Matcha patch is not applied. Run `scripts/setup_vendor.sh`. |
| Server fails at startup: `TTS_SR=… but the TTS checkpoint was trained at …` | Set `TTS_SR=22050` on both sides. |
| `phonemizer` / espeak errors | Install `espeak-ng`. |
| Agent joins but never speaks | Check `ANTHROPIC_API_KEY`, the worker logs, and `scripts/smoke_tts.sh`. |
| `TTS server returns … Hz but agent TTS_SR=…` | `TTS_SR` differs between agent and server. |
| ASR returns empty text | Audio shorter than 0.15 s, or the wrong `sr` query param. |
| Agent cuts the caller off | Increase `MIN_ENDPOINTING_DELAY`. |
| Echo or the agent hears itself (console mode) | Use headphones. |
| Call does not reach the agent | Check the dispatch rule is attached to the number, the worker is running in `dev`/`start`, and `LIVEKIT_URL` matches the project. |
| NeMo import errors after changing dependencies | Keep the constraints in `pyproject.toml` (`numpy<2`, `huggingface-hub==0.23.2`, `transformers<4.45`, `lightning<2.6`, `pyarrow<21`). |

## Known limitations

- ASR is non-streaming, so transcription starts only after the caller stops speaking.
- TTS is synthesized sentence by sentence, not token by token.
- VAD-based turn detection is simple and can mis-time turns in a language with many mid-sentence pauses.
- The ASR often drops chandrabindu (ँ) and writes numbers as digits; harmless for the LLM, but relevant if transcripts are stored.
- Speakerphone calls can be rough (no echo handling beyond the transport's).
- Code-switching between Nepali and English depends on both models.

## Roadmap

- [ ] Adaptive, transcript-aware endpointing for Nepali.
- [ ] Streaming ASR with partial transcripts.
- [ ] Backchannel and filler audio ("हो", "अँ", "एक छिन है...") from a pre-generated clip library.
- [ ] Tool calling (weather, reminders, search, document Q&A).
- [ ] 8 kHz telephony augmentation to improve ASR on phone audio.
- [ ] Per-call logging with consent, and a regression suite built from real calls.
- [ ] Fine-tune the HiFi-GAN vocoder on the TTS speakers.
- [ ] Turn-taking predictor trained on collected two-channel Nepali conversations.

## Privacy, consent, and safety

- Tell callers at the start of the call if audio or transcripts are recorded or stored, and obtain consent before using them for training.
- Do not log or retain more data than you need. Store recordings and transcripts securely and set a retention period.
- Do not collect sensitive personal information in the demo (national ID, bank details, passwords); the system prompt also tells the agent not to ask for it.
- If you add tools that take actions (payments, bookings, messages), require explicit spoken confirmation and keep an audit log.
- Treat the LLM's output as untrusted when it triggers actions, and validate tool arguments in code.

## Cost notes

Costs come from four places: LiveKit (telephony minutes and agent or room usage), the LLM (per token), the GPU running the models, and the caller's phone charges if the number is international. Set a maximum call length (already capped) and review LiveKit's and Anthropic's current pricing before sharing the number publicly.

## License

Add your license here (for example MIT or Apache-2.0). Check the licenses of the datasets and base models behind the ASR (AI4Bharat IndicConformer) and TTS (Matcha-TTS, HiFi-GAN) before any commercial use.
