# Nepali Voice Agent

Call a phone number and have a natural spoken conversation in Nepali with an LLM.

This project connects a custom Nepali ASR model and a custom Nepali TTS model to an LLM served by [Groq](https://groq.com) (free tier) through [LiveKit Agents](https://docs.livekit.io/agents/), and exposes the result over a LiveKit phone number (SIP), a browser, or your local microphone.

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
                                   │ Groq LLM (Llama 3.3 70B, streaming)  │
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
5. [Running it: step by step](#running-it-step-by-step)
6. [Configuration reference](#configuration-reference)
7. [Model server API contract](#model-server-api-contract)
8. [Testing](#testing)
9. [Customization](#customization)
10. [Latency](#latency)
11. [Deployment](#deployment)
12. [Troubleshooting](#troubleshooting)
13. [Known limitations](#known-limitations)
14. [Roadmap](#roadmap)
15. [Privacy, consent, and safety](#privacy-consent-and-safety)
16. [Cost notes](#cost-notes)
17. [License](#license)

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
4. **LLM.** The transcript goes to a Groq-hosted LLM (`llama-3.3-70b-versatile` by default) with a spoken-style system prompt (`agent/prompts.py`). Tokens stream back.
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
│   ├── config.py           #   settings from application.yml (model_server + shared)
│   ├── dependencies.py     #   service providers, optional X-API-Key check
│   ├── api/v1/             #   /v1/asr/transcribe, /v1/tts/synthesize, /v1/health
│   ├── services/           #   PCM/resampling, speech-safe text, ASR/TTS orchestration
│   └── ml/                 #   NeMo + Matcha wrappers and the load-once registry
├── agent/                  # LiveKit agent worker (CPU, no torch)
│   ├── config.py           #   settings from application.yml (livekit, groq, agent, shared)
│   ├── worker.py           #   AgentSession: VAD, STT, Groq LLM, TTS, turn handling, call limit
│   ├── prompts.py          #   system prompt (persona, spoken style) and greeting
│   └── plugins/            #   NepaliSTT, NepaliTTS
├── common/yaml_config.py   # loads application.yml for both processes
├── application.example.yml # config template (committed)
├── application.yml         # your config + secrets (git-ignored)
├── patches/matcha-nepali.patch
├── scripts/                # setup_vendor.sh, smoke_tts.sh
├── tests/{unit,integration}/
├── docker/                 # Dockerfile.models, Dockerfile.agent, docker-compose.yml
├── vendor/                 # git-ignored: Matcha-TTS + AI4Bharat NeMo checkouts
├── asr/, tts/              # git-ignored model files
└── pyproject.toml          # uv project; extras: agent, models
```

## Running it: step by step

When everything is running there are **three pieces**:

1. **The model server** (`app/`). It holds the ASR and TTS models on the GPU and answers HTTP requests on port 9000.
2. **The agent worker** (`python -m agent ...`). It listens to the caller, sends audio to the model server, asks the LLM on Groq what to say, and plays the reply.
3. **A way to talk to it**, from easiest to hardest:
   - your own **mic and speakers** (`console` mode; needs only a free Groq key),
   - a **browser** (LiveKit Agents Playground),
   - a real **phone number**.

You'll use two terminals: one for the model server, one for the agent.

> **Once everything is set up, the daily routine is:**
> ```bash
> # terminal 1                                   # terminal 2
> uv run uvicorn app.main:app --port 9000        uv run python -m agent console   # or: dev
> ```

### Step 1: Check the machine

- **OS:** Linux. Developed on Fedora 44; Ubuntu 22.04+ works the same way with `apt` package names.
- **GPU:** an NVIDIA GPU with a recent driver (CUDA 12.8 support, which you need for RTX 50-series cards). `nvidia-smi` should list your GPU. Both models together use about 1.1 GB of VRAM.
  - No GPU? The server also runs on CPU with `DEVICE=cpu`. It's slower but usable for testing: about 250 ms per TTS sentence and 130 ms per ASR utterance on a desktop CPU.
- **Disk:** about 8 GB for the Python environment (torch, NeMo), plus uv's download cache, plus about 0.8 GB of model files.

```bash
nvidia-smi        # should show your GPU and driver version
```

### Step 2: Install system packages

| Package | Why |
|---|---|
| `git`, `curl` | Fetch the code, the third-party repos, and the vocoder |
| `espeak-ng` | Converts Nepali text to phonemes for the TTS (**required**) |
| `gcc` / `build-essential` | Compiles Matcha-TTS's small Cython extension |
| `portaudio` / `libportaudio2` | Mic and speaker access for `console` mode |
| `ffmpeg` | Optional: plays audio in the smoke test |

```bash
# Fedora
sudo dnf install git curl espeak-ng gcc portaudio ffmpeg-free

# Ubuntu / Debian
sudo apt install git curl espeak-ng build-essential libportaudio2 ffmpeg
```

Check that espeak-ng speaks Nepali:

```bash
espeak-ng -v ne -q --ipa "नमस्ते"     # prints IPA, e.g. nəmˈʌsteː
```

### Step 3: Install uv

[uv](https://docs.astral.sh/uv/) manages Python and all dependencies for this project.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# open a new terminal, then:
uv --version
```

### Step 4: Get the code

```bash
git clone https://github.com/paudel-apil/nepali-voice.git
cd nepali-voice
```

The repository is private, so you need access to it and to be logged in to GitHub (for example with `gh auth login`).

### Step 5: Put the model files in place

The weights are too large for git, so copy them in yourself:

```
nepali-voice/
├── asr/indicconformer_ne_full_ft.nemo    (~523 MB)
└── tts/last.ckpt                         (~240 MB)
```

Check that they are real model files and not a download error page. Downloads from SharePoint or OneDrive sometimes save a small HTML login page instead of the file.

```bash
ls -lh asr tts
file asr/indicconformer_ne_full_ft.nemo   # must say: POSIX tar archive
file tts/last.ckpt                        # must say: Zip archive data (or "data")
```

### Step 6: Set up the third-party code (`vendor/`)

```bash
scripts/setup_vendor.sh
```

This script:

1. Clones **Matcha-TTS** into `vendor/Matcha-TTS` at a pinned commit and applies `patches/matcha-nepali.patch`. The patch adds the `nepali_cleaners` text frontend and the 6 extra symbols the TTS checkpoint needs.
2. Clones **AI4Bharat's NeMo fork** (branch `nemo-v2`) into `vendor/NeMo`. The ASR model needs this fork; regular NeMo can't run it.
3. Downloads the **HiFi-GAN vocoder** to `tts/hifigan_univ_v1` (about 55 MB). The vocoder turns the TTS output into audio.

It is safe to run again. `vendor/` is git-ignored, so never commit it.

### Step 7: Create the Python environment

```bash
uv python install 3.11              # NeMo 1.23 and Matcha need Python 3.11
uv sync --all-extras --group dev    # first run downloads several GB (torch, NeMo, ...)
```

`uv sync` creates `.venv/` with everything: torch (CUDA 12.8 build), NeMo, Matcha-TTS, FastAPI, LiveKit Agents and the test tools. Prefix commands with `uv run`, or activate the env with `source .venv/bin/activate`.

Check that the GPU is visible from Python:

```bash
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
# 2.11.0+cu128 True NVIDIA GeForce RTX 5060 Ti
```

### Step 8: Get API keys and fill in `application.yml`

All configuration and secrets live in one YAML file, **`application.yml`**, in the project root. Both the model server and the agent read it. It is git-ignored, so never commit it. The committed **`application.example.yml`** is the template.

| Key in `application.yml` | Where to get it | Needed for |
|---|---|---|
| `groq.api_key` | [Groq Console](https://console.groq.com/keys) → **Create API Key** (free; starts with `gsk_`) | Every mode (the agent's brain) |
| `livekit.url`, `livekit.api_key`, `livekit.api_secret` | [LiveKit Cloud](https://cloud.livekit.io): create a project, then **Settings → API keys**. The URL looks like `wss://<project>.livekit.cloud`. | Browser and phone (`dev`/`start`). Not needed for `console`. |

```bash
cp application.example.yml application.yml    # skip if application.yml already exists
nano application.yml                           # or any editor
```

Replace every `YOUR_...` value with your real one. A value that still starts with `YOUR_` counts as "not set". The parts you must edit:

```yaml
livekit:
  url: wss://my-project-abc123.livekit.cloud
  api_key: APIxxxxxxxxxxxx
  api_secret: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

groq:
  api_key: gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
  model: llama-3.3-70b-versatile
```

Everything else already has working defaults; see [Configuration reference](#configuration-reference). If a required key is missing, the agent stops at startup and names it, for example `error: missing groq.api_key in .../application.yml`.

### Step 9: Start the model server (terminal 1)

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 9000
```

It loads both models, runs a warm-up, and then accepts requests. This takes about 15 seconds. Wait for these lines:

```
INFO app.ml.registry: warm-up done: tts 48 ms, asr 41 ms, round-trip transcript 'नमस्ते तपाईलाई कस्तो छ'
INFO app.main: models ready (tts_sr=22050)
INFO:     Application startup complete.
```

The warm-up synthesizes a sentence and transcribes it back. If the transcript looks like Nepali, both models work.

Leave this terminal running. In a second terminal, check it:

```bash
curl http://localhost:9000/v1/health
# {"status":"ready","tts_sr":22050}

scripts/smoke_tts.sh "नमस्ते, तपाईंलाई कस्तो छ?"   # uses agent.models_url and shared.models_api_key from application.yml
# synthesized ... bytes @ 22050 Hz
# ASR round trip: {"text":"नमस्ते तपाईलाई कस्तो छ"}
# (and plays the audio if ffmpeg is installed)
```

Interactive API docs are at http://localhost:9000/docs.

### Step 10 (optional): Run the tests

```bash
uv run pytest            # fast unit tests, no GPU or model files needed
uv run pytest -m gpu     # loads the real models and checks a TTS -> ASR round trip
```

### Step 11: Talk to it from your computer (terminal 2)

The model server must be running (step 9).

```bash
uv run python -m agent console
```

- **Use headphones**; otherwise the agent hears itself through your speakers.
- The agent greets you in Nepali. Speak Nepali, pause, and it answers. You can interrupt it while it talks.
- This mode needs only `groq.api_key`. No LiveKit server or account is used.
- Stop with `Ctrl+C`.
- livekit-agents 1.8 prints a notice that `console` is deprecated in favour of the LiveKit CLI's `lk agent console` ([setup](https://docs.livekit.io/reference/developer-tools/livekit-cli/#setup)). The built-in command still works.

### Step 12: Talk to it from a browser

1. Make sure `livekit.url`, `livekit.api_key` and `livekit.api_secret` are filled in in `application.yml`.
2. In terminal 2, start the worker in development mode (it auto-reloads when you edit code):
   ```bash
   uv run python -m agent dev
   ```
   It connects **out** to LiveKit Cloud and waits for rooms. You don't need a public IP, port forwarding or a tunnel.
3. Open the [LiveKit Agents Playground](https://agents-playground.livekit.io), sign in with your LiveKit account, pick the same project, and click **Connect**.
4. Allow microphone access. The worker is dispatched into the room automatically and greets you.

### Step 13: Talk to it over the phone

Keep the worker running in `dev` (or `start`) mode, then:

1. In the LiveKit dashboard open **Telephony → Phone Numbers → Buy number**. Check which countries and number types your plan offers.
2. Create a **dispatch rule** for that number. Use an **individual** rule so each call gets its own room (for example with the room prefix `call-`). The worker registers without an agent name, so it joins new rooms automatically.
3. Dial the number.

Notes:

- If the number is outside Nepal, callers pay international rates. For demos, use a SIP softphone or the browser Playground.
- Trial or free-tier telephony may limit who can call and for how many minutes.
- CLI alternative for dispatch rules: `lk sip dispatch create <rule.json>`.
- To behave differently per caller, read the SIP participant attributes (such as `sip.phoneNumber`) in `agent/worker.py`'s entrypoint.

### Step 14: Run it for real (production mode)

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 9000     # model server
uv run python -m agent start                                  # worker, no auto-reload
```

Run both under a process manager (systemd, or the Docker setup below) so they restart on failure and on boot. You can run several `agent start` workers; LiveKit spreads calls across them.

### Running the agent and model server on different machines

The worker is light (CPU only), so it can run anywhere. The model server needs the GPU.

1. On the GPU machine, set a shared secret in `application.yml` and bind to the network:
   ```yaml
   shared:
     models_api_key: some-long-random-string
   ```
   ```bash
   uv run uvicorn app.main:app --host 0.0.0.0 --port 9000
   ```
   Only allow port 9000 from the agent machine (firewall or private network), and put TLS in front if it crosses the internet.
2. On the agent machine you only need the agent dependencies, not `vendor/` or the GPU:
   ```bash
   uv sync --frozen --extra agent
   ```
   In its `application.yml`, set `agent.models_url: http://<gpu-machine>:9000` and the same `shared.models_api_key`, then run `uv run python -m agent start`.

### Running with Docker

Two images: `docker/Dockerfile.models` (GPU model server) and `docker/Dockerfile.agent` (CPU worker, installs only the `agent` extra from `uv.lock`).

Prerequisites: steps 4–6 and 8 (code, model files, `scripts/setup_vendor.sh`, `application.yml`), plus the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) so containers can use the GPU.

```bash
docker compose -f docker/docker-compose.yml up --build
```

- `application.yml` and the model files (`asr/`, `tts/`) are mounted read-only; they are not copied into the images.
- The model server is only reachable from the agent container, because the compose file does not publish port 9000 to the host.
- The agent waits until the model server's health check passes.
- With **Podman** instead of Docker, generate the GPU device spec once with `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`, and run the model container with `--device nvidia.com/gpu=all`.

## Configuration reference

Everything is configured in **`application.yml`**. The template, `application.example.yml`, lists every key with a comment; a test keeps the two in sync. Each process reads only its own sections:

| Section | Read by | Keys |
|---|---|---|
| `livekit` | agent | `url`, `api_key`, `api_secret`. LiveKit project credentials; not needed for `console`. |
| `groq` | agent | `api_key`; `model` (default `llama-3.3-70b-versatile`); `temperature` (0.6); `max_completion_tokens` (300); `reasoning_effort` (only for reasoning models, e.g. `low`). |
| `agent` | agent | `models_url` (default `http://localhost:9000`); `min_endpointing_delay` / `max_endpointing_delay` (0.6 / 3.0 s of silence before a turn ends); `max_call_duration_s` (900); `stt_timeout_s` / `tts_timeout_s` (10 / 15 s per request). |
| `model_server` | server | `device` (`cuda`/`cpu`); `asr_model_path`, `tts_ckpt_path`, `tts_vocoder_path` (relative to the project root); `asr_decoder` (`rnnt` more accurate, `ctc` faster); `tts_speaker_id` (0 or 1); `tts_n_timesteps` (10), `tts_temperature` (0.667), `tts_length_scale` (1.0, >1 slower speech); `asr_min_audio_seconds` / `asr_max_audio_seconds` (0.15 / 60); `tts_max_chars` (600); `log_level`. |
| `shared` | both | `tts_sr` (**22050**, must match the TTS checkpoint; the server refuses to start otherwise, and the agent rejects audio with a different `X-Sample-Rate`); `models_api_key` (optional; when set, the server requires it as `X-API-Key` and the agent sends it). |

Groq models on the free tier that work with this agent:

| `groq.model` | Notes |
|---|---|
| `llama-3.3-70b-versatile` | Default. Fast, no reasoning step, decent Nepali. |
| `openai/gpt-oss-120b` | Stronger multilingual output; a reasoning model, so set `reasoning_effort: low` to keep latency down. |
| `moonshotai/kimi-k2-instruct-0905` | Strong, non-reasoning. |
| `qwen/qwen3-32b` | Reasoning model; set `reasoning_effort`. |
| `llama-3.1-8b-instant` | Fastest; weaker Nepali. |

The free tier is rate limited (requests and tokens per minute and per day; see [Groq's limits page](https://console.groq.com/settings/limits)). That's fine for testing, but a busy phone line needs a paid plan.

**Overrides:**
- Any key can be overridden by an environment variable with the same upper-case name, flattened with its section prefix for `livekit` and `groq`: `GROQ_MODEL`, `LIVEKIT_URL`, `DEVICE`, `TTS_SPEAKER_ID`, `MODELS_URL`, and so on.
- `APP_CONFIG=/path/to/other.yml` points both processes at a different file.

## Model server API contract

### `POST /v1/asr/transcribe?sr=<sample_rate>`

- **Body:** raw little-endian 16-bit mono PCM (`application/octet-stream`).
- **`sr`:** sample rate of the body. One of 8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000; anything else is rejected with 400. The server resamples to 16 kHz.
- **Size limit:** at most `asr_max_audio_seconds` (default 60 s) of audio; larger bodies are rejected with 413 as soon as the limit is passed.
- **Response:** `{"text": "<Nepali transcript>"}`. Clips shorter than 0.15 s return `""`.

### `POST /v1/tts/synthesize`

- **Body:** `{"text": "<Nepali text>"}`. One sentence is ideal; the maximum is 600 characters. Markdown, links, emoji and symbols are stripped first, and text with nothing speakable returns an empty body.
- **Response:** raw 16-bit mono PCM at `TTS_SR`, with an `X-Sample-Rate` header.

### `GET /v1/health`

Returns `200 {"status": "ready"}` once both models are loaded and warmed up, and `503 {"status": "loading"}` before that.

Errors are JSON: `{"error": "bad_audio" | "bad_text" | "payload_too_large" | "model_not_ready", "detail": "..."}`.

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

## Customization

### Persona and speaking style

Edit `INSTRUCTIONS` in `agent/prompts.py`. It already asks for 1 to 3 short sentences, no markdown, lists, emoji or symbols, and numbers written as words. The model server also strips markdown and symbols before synthesis as a safety net (`app/services/text.py`).

### Greeting

The greeting is `session.generate_reply(instructions=GREETING_INSTRUCTIONS)` at the end of the entrypoint. Replace it with `session.say("<fixed Nepali text>")` for a fixed greeting with no LLM latency.

### Different LLM

Change `groq.model` in `application.yml` (see the model table in [Configuration reference](#configuration-reference)), or swap `build_llm()` in `agent/worker.py` for another LiveKit LLM plugin. Test its Nepali quality first; small, fast models often write worse Nepali.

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
| LLM first token | Groq is already very fast; use a non-reasoning model (or `reasoning_effort: low`), short spoken answers, and `preemptive_generation` (on). |
| Network | Run the model server close to the agent worker (same machine or region). |

## Deployment

The worker opens an outbound connection to LiveKit, so it needs no public IP or tunnel.

- **Containers:** see [Running with Docker](#running-with-docker).
- **Model server:** don't expose it to the internet. Keep it on a private network (the compose file doesn't publish its port), or set `MODELS_API_KEY` and put TLS in front.
- **Scaling:** each call is one agent job. GPU inference is serialized per model inside one server process, so measure concurrent calls before sharing the number widely; add server replicas behind a load balancer when needed.
- **Secrets:** keep `application.yml` readable only by the service user (`chmod 600 application.yml`), or inject secrets as environment variables from your platform's secret store; they override the file.
- **Safety limits:** calls are capped at `MAX_CALL_DURATION_S`.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Server fails at startup: "checkpoint expects 184 symbols" | The Matcha patch is not applied. Run `scripts/setup_vendor.sh`. |
| Server fails at startup: `TTS_SR=… but the TTS checkpoint was trained at …` | Set `TTS_SR=22050` on both sides. |
| `phonemizer` / espeak errors | Install `espeak-ng`. |
| `error: missing groq.api_key ...` at startup | Fill in that key in `application.yml` (values starting with `YOUR_` count as unset). |
| Agent joins but never speaks | Check `groq.api_key`, the worker logs (a Groq `429` means you hit the free-tier rate limit), and `scripts/smoke_tts.sh`. |
| `TTS server returns … Hz but agent TTS_SR=…` | `TTS_SR` differs between agent and server. |
| ASR returns empty text | Audio shorter than 0.15 s, or the wrong `sr` query param. |
| ASR returns 400 `unsupported sample rate` | Send audio at a standard rate (8–48 kHz list in the API contract). |
| TTS errors after ~10 s on long sentences | Raise `agent.tts_timeout_s` (default 15 s). |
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

Costs come from four places: LiveKit (telephony minutes and agent or room usage), the LLM (per token), the GPU running the models, and the caller's phone charges if the number is international. Set a maximum call length (already capped) and review LiveKit's pricing and Groq's free-tier limits (and paid pricing) before sharing the number publicly.

## License

Add your license here (for example MIT or Apache-2.0). Check the licenses of the datasets and base models behind the ASR (AI4Bharat IndicConformer) and TTS (Matcha-TTS, HiFi-GAN) before any commercial use.
