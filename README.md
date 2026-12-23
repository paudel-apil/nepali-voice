# Nepali Voice Agent (आवाज)

Have a natural spoken conversation in Nepali with an LLM, from a browser call page, a phone number, or your own microphone.

This project connects a custom Nepali ASR model and a custom Nepali TTS model to an LLM served by [Groq](https://groq.com) (free tier) through [LiveKit Agents](https://docs.livekit.io/agents/). It runs on your GPU machine, or 24/7 on a free Oracle Cloud VM without your PC.

```
 Browser call page (web/, https)          Caller's phone
        │  WebRTC                               │  PSTN (Nepali SIM forwarding → LiveKit number)
        ▼                                       ▼
 ┌──────────────────────── LiveKit Cloud (free Build plan) ─────────────────────────┐
 │  new room per call: "web-xxxx" (browser) / "call-xxxx" (phone dispatch rule)     │
 └──────────────────────────────────────────────────────────────────────────────────┘
                                │  the worker dials OUT to LiveKit (no public IP needed)
                                ▼
                 Agent worker (python -m agent, CPU, no torch)
                  ┌──────────────────────────────────────────┐
  caller audio ─► │ Silero VAD                               │
                  │   └► NepaliSTT ──HTTP──► /v1/asr/...     │
                  │ Groq LLM (Llama 3.3 70B, streaming)      │
  caller hears ◄─ │ NepaliTTS ──HTTP──► /v1/tts/...          │
                  └──────────────────────────────────────────┘
                                │
                 Model server (FastAPI, app/, GPU or CPU)
                 IndicConformer ASR · Matcha-TTS + HiFi-GAN
```

> **Status (2026-11-21).** Verified on the dev machine: unit tests, the GPU TTS→ASR test, the CPU Docker image (TTS→ASR CER 1.3 %), and a real end-to-end browser call (call page → LiveKit Cloud → agent → models). **Not yet tried on a real Oracle VM**: the arm64 build, `provision_oracle.sh`, `deploy_oracle.sh` and the HTTPS certificate. The phone route via a Nepali SIM is researched but not yet tested. Open issues from QA are listed under [Known limitations](#known-limitations).

---

## Table of contents

1. [Run it now (quick start)](#run-it-now-quick-start)
2. [Features](#features)
3. [How it works](#how-it-works)
4. [Models](#models)
5. [Project structure](#project-structure)
6. [Setup: step by step](#setup-step-by-step)
7. [Phone calls from Nepal](#phone-calls-from-nepal)
8. [Configuration reference](#configuration-reference)
9. [APIs](#apis)
10. [Testing](#testing)
11. [Customization](#customization)
12. [Latency](#latency)
13. [Deployment](#deployment) (Docker, split machines, **Oracle Cloud Always Free**)
14. [Troubleshooting](#troubleshooting)
15. [Known limitations](#known-limitations)
16. [Roadmap](#roadmap)
17. [Privacy, consent, and safety](#privacy-consent-and-safety)
18. [Cost notes](#cost-notes)
19. [Research notes](#research-notes)
20. [License](#license)

---

## Run it now (quick start)

This assumes setup is already done (steps 1–8 below: system packages, model files, `vendor/`, `uv sync`, and `application.yml` with Groq and LiveKit keys).

**Three terminals, from the repo root:**

```bash
# 1. Model server (GPU). Wait for "models ready" (~15 s).
uv run uvicorn app.main:app --host 127.0.0.1 --port 9000

# 2. Agent worker. Connects out to LiveKit Cloud and waits for calls.
uv run python -m agent dev

# 3. Browser call page.
uv run python -m web
```

Then open **http://localhost:8080**, press **कल गर्नुहोस् · Start call**, allow the microphone, and speak Nepali. Use headphones.

**Other ways to talk to it:**

| Want | Run |
|---|---|
| Talk through your PC's mic, no LiveKit account | terminal 1 + `uv run python -m agent console` (needs only `groq.api_key`) |
| Check the models work | `scripts/smoke_tts.sh "नमस्ते"` (synthesizes, transcribes back, plays) |
| Check a CPU is fast enough | `uv run python scripts/bench_models.py` |
| Phone call | terminals 1 + 2, then see [Phone calls from Nepal](#phone-calls-from-nepal) |
| Run it 24/7 without your PC | see [Deploying without your PC](#deploying-without-your-pc-oracle-cloud-always-free) |

Stop each process with `Ctrl+C`. **Only one agent worker should be registered with your LiveKit project at a time.** If the Oracle VM is running, stop the local `agent dev`, or calls may go to your PC.

## Features

- Spoken Nepali conversation from a browser call page, a real phone number, or the local console.
- Fine-tuned Nepali ASR (IndicConformer, NeMo) and Nepali TTS (Matcha-TTS + HiFi-GAN), served over HTTP.
- A Nepali-first browser call page (`web/`). It has a live Devanagari transcript of both sides, shows the agent's state (listening, thinking, speaking), has a mute button, and supports an optional access code.
- Streaming LLM output split into sentences, so speech starts before the full reply is written.
- Barge-in: the caller can interrupt, and the agent stops speaking.
- Speculative response generation (`preemptive_generation`) to hide LLM latency.
- The models run in a separate service, so the agent worker stays light (no torch) and the models can live on a GPU machine or a CPU-only VM.
- Free 24/7 hosting recipe: one Oracle Cloud Always Free ARM VM running everything, with Caddy for HTTPS.

## How it works

1. **A call starts.** The browser page asks `web/` for a LiveKit token and joins a fresh room `web-xxxx`. A phone call lands on the LiveKit number, and a dispatch rule creates room `call-xxxx`. Either way, the agent worker joins the new room automatically.
2. **Voice activity detection.** Silero VAD finds where the caller starts and stops speaking.
3. **ASR.** `NepaliSTT` (`agent/plugins/nepali_stt.py`) wraps the ASR as a LiveKit STT plugin. It is non-streaming, so it is wrapped in `stt.StreamAdapter`, which uses the VAD to cut audio into utterances and sends each one to `POST /v1/asr/transcribe`.
4. **LLM.** The transcript goes to a Groq-hosted LLM (`llama-3.3-70b-versatile` by default) with a spoken-style system prompt (`agent/prompts.py`). Tokens stream back.
5. **TTS.** `NepaliTTS` (`agent/plugins/nepali_tts.py`) wraps the TTS as a LiveKit TTS plugin. LiveKit splits the streaming LLM text into sentences and calls `POST /v1/tts/synthesize` for each one, then plays the audio into the room.
6. **Interruptions.** If the caller speaks while the agent is talking, LiveKit cancels the current speech and listens.
7. **Transcript and state.** The agent publishes transcriptions (`lk.transcription` text streams) and its state (`lk.agent.state`), which the call page displays.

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

`tests/unit/test_nepali_cleaners.py` pins the table. The phonemes also depend on the **espeak-ng version** (the dev machine and the CPU Docker image use 1.52). Re-run the TTS→ASR check after changing it.

## Project structure

```
.
├── app/                    # Model server (FastAPI, GPU or CPU)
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
├── web/                    # Browser call page (CPU, no torch): `uv run python -m web`
│   ├── config.py           #   settings from application.yml (livekit + web)
│   ├── main.py             #   /api/token (LiveKit token), /api/config, /api/health, static page
│   └── static/             #   index.html, styles.css, app.js (plain JS, livekit-client from CDN)
├── common/yaml_config.py   # loads application.yml for all processes
├── application.example.yml # config template (committed)
├── application.yml         # your config + secrets (git-ignored)
├── patches/matcha-nepali.patch
├── scripts/                # setup_vendor.sh, smoke_tts.sh, bench_models.py,
│                           #   provision_oracle.sh, deploy_oracle.sh
├── docker/                 # Dockerfile.models (GPU), Dockerfile.models-cpu, Dockerfile.agent,
│                           #   Dockerfile.web, docker-compose.yml (GPU box),
│                           #   compose.oracle.yml + Caddyfile (CPU-only VM)
├── docs/research/          # telephony.md (Nepal phone numbers), deployment.md (free hosting)
├── tests/{unit,integration}/
├── vendor/                 # git-ignored: Matcha-TTS + AI4Bharat NeMo checkouts
├── asr/, tts/              # git-ignored model files
└── pyproject.toml          # uv project; extras: agent, web, models + (cpu | cu128)
```

## Setup: step by step

When everything is running there are **three processes** plus a way to talk to it:

1. **The model server** (`app/`). It holds the ASR and TTS models (GPU, or CPU on a server) and answers HTTP on port 9000.
2. **The agent worker** (`python -m agent ...`). It listens to the caller, sends audio to the model server, asks the LLM on Groq what to say, and plays the reply.
3. **The web server** (`python -m web`). It serves the call page and issues LiveKit tokens. It's optional if you only use the console or the phone.

### Step 1: Check the machine

- **OS:** Linux. Developed on Fedora 44; Ubuntu 22.04+ works the same way with `apt` package names.
- **GPU:** an NVIDIA GPU with a recent driver (CUDA 12.8 support, which you need for RTX 50-series cards). `nvidia-smi` should list your GPU. Both models together use about 1.1 GB of VRAM.
  - No GPU? The server also runs on CPU (`--extra cpu` in step 7, `DEVICE=cpu`). On 4 desktop cores, one TTS sentence takes about 0.5 s and a 3 s ASR clip about 0.2 s; on 2 cores, about 0.8 s and 0.35 s. See [Latency](#latency).
- **Disk:** about 8 GB for the GPU Python environment (torch, NeMo), about 3 GB for the CPU one, plus uv's download cache and about 0.8 GB of model files.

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
espeak-ng --version                   # 1.52 matches the dev machine and the CPU image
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

The repository is public, so no GitHub login is needed.

### Step 5: Put the model files in place

The fine-tuned weights are too large for git, so they are not in this repository:

- **ASR:** not published yet. The model server needs this file to start.
- **TTS:** training checkpoints are on [Hugging Face](https://huggingface.co/paudelapil), but there is no packaged release yet. This version of the code expects a 2-speaker Matcha-TTS checkpoint (speaker 0 female, 1 male).

Once you have both files, put them here:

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

# NVIDIA GPU machine (everything, including dev tools):
uv sync --extra models --extra cu128 --extra agent --extra web --group dev

# CPU-only machine (no NVIDIA GPU):
uv sync --extra models --extra cpu --extra agent --extra web --group dev
```

The extras:

| Extra | Installs | Who needs it |
|---|---|---|
| `models` | NeMo, Matcha-TTS, FastAPI, … | model server |
| `cu128` / `cpu` | torch, torchaudio, torchvision (CUDA 12.8 build / CPU-only build, x86_64 and arm64) | model server: pick **exactly one** |
| `agent` | LiveKit Agents, Groq and Silero plugins (no torch) | agent worker |
| `web` | FastAPI, uvicorn, livekit-api (no torch) | call page |

- `cu128` and `cpu` are declared as conflicting, so **`uv sync --all-extras` fails by design**.
- Always pair `--extra models` with one of them. On its own, it pulls the default PyPI torch plus about 15 NVIDIA CUDA packages.
- A machine that only runs the agent or the page needs just `uv sync --extra agent` or `uv sync --extra web`.
- Prefix commands with `uv run`, or activate the env with `source .venv/bin/activate`.

Check that the GPU is visible from Python:

```bash
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
# 2.11.0+cu128 True NVIDIA GeForce RTX 5060 Ti
```

### Step 8: Get API keys and fill in `application.yml`

All configuration and secrets live in one YAML file, **`application.yml`**, in the project root. Every process reads it. It is git-ignored, so never commit it. The committed **`application.example.yml`** is the template. **Don't use `.env` files.** Environment variables with the same upper-case name override the file.

| Key in `application.yml` | Where to get it | Needed for |
|---|---|---|
| `groq.api_key` | [Groq Console](https://console.groq.com/keys) → **Create API Key** (free; starts with `gsk_`) | Every mode (the agent's brain) |
| `livekit.url`, `livekit.api_key`, `livekit.api_secret` | [LiveKit Cloud](https://cloud.livekit.io): create a project, then **Settings → API keys**. The URL looks like `wss://<project>.livekit.cloud`. | Browser page and phone (`dev`/`start`). Not needed for `console`. |
| `web.access_code` | Choose one (quoted, 8+ characters) | Only when the page is reachable by others (required for the Oracle deployment) |

```bash
cp application.example.yml application.yml    # skip if application.yml already exists
chmod 600 application.yml                      # it holds secrets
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

Leave this terminal running. In another terminal, check it:

```bash
curl http://localhost:9000/v1/health
# {"status":"ready","tts_sr":22050}

scripts/smoke_tts.sh "नमस्ते, तपाईंलाई कस्तो छ?"   # uses agent.models_url and shared.models_api_key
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

### Step 11: Talk to it from your computer (console mode)

The model server must be running (step 9).

```bash
uv run python -m agent console
```

- **Use headphones**; otherwise the agent hears itself through your speakers.
- The agent greets you in Nepali. Speak Nepali, pause, and it answers. You can interrupt it while it talks.
- This mode needs only `groq.api_key`. No LiveKit server or account is used.
- Stop with `Ctrl+C`.
- livekit-agents 1.8 prints a notice that `console` is deprecated in favour of the LiveKit CLI's `lk agent console`. The built-in command still works.

### Step 12: Talk to it from a browser (the call page)

1. Fill in the `livekit:` section of `application.yml`.
2. Terminal 2: start the worker in development mode (it auto-reloads when you edit code):
   ```bash
   uv run python -m agent dev
   ```
   It connects **out** to LiveKit Cloud and waits for rooms. You don't need a public IP, port forwarding or a tunnel.
3. Terminal 3: start the call page:
   ```bash
   uv run python -m web          # http://127.0.0.1:8080 (web.host / web.port)
   ```
   Use `python -m web` rather than plain `uvicorn web.main:app`: it checks the settings at startup, so a bad `web.access_code` stops it with a clear message instead of failing later on every request.
4. Open **http://localhost:8080**, press **कल गर्नुहोस् · Start call** and allow the microphone. Each call gets a fresh room (`web-<random>`), and the worker joins it within a few seconds and greets you. `M` toggles mute; the red button hangs up.

What you see: a status line (connecting → listening / thinking / speaking, in Nepali and English), a call timer, and a live transcript of both sides.

Notes:

- **The microphone only works on `https://` or `http://localhost`.** To use the page from your phone or another device, put it behind HTTPS (Caddy, as in the Oracle setup, or a tunnel) and set `web.host: 0.0.0.0`.
- **Anyone who can open the page can start calls on your LiveKit, Groq and GPU quota.** Set `web.access_code` whenever others can reach the page; the page then asks for it. Quote it in YAML (`access_code: "0123"`, because YAML reads unquoted `0123` as the number 83, and an unquoted number is refused) and make it long, because attempts are not rate-limited.
- The page loads `livekit-client` 2.23.0 (pinned, with an integrity hash) from jsDelivr and fonts from Google Fonts, so the browser needs internet access.
- Alternative without the page: the [LiveKit Agents Playground](https://agents-playground.livekit.io). Sign in, pick the same project, and click **Connect**.

### Step 13: Talk to it over the phone

See [Phone calls from Nepal](#phone-calls-from-nepal).

### Step 14: Run it for real (production mode)

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 9000     # model server
uv run python -m agent start                                  # worker, no auto-reload
uv run python -m web                                          # call page (behind HTTPS if public)
```

Run them under a process manager (systemd, or Docker) so they restart on failure and on boot. To run it without your PC, use the [Oracle Cloud setup](#deploying-without-your-pc-oracle-cloud-always-free).

## Phone calls from Nepal

**Short version:** no affordable +977 number can be plugged into LiveKit today. Twilio and Plivo sell no Nepal voice numbers. Telnyx has Nepal toll-free only, with KYC and no published price, and resellers start at about $62/month. Nepal Telecom's own toll-free and SIP products need a registered Nepali company. Full comparison and sources: [`docs/research/telephony.md`](docs/research/telephony.md).

**Recommended: a Nepali SIM that forwards to LiveKit's free US number.**

- **For callers:** they dial an ordinary Nepali mobile number (98x…) at local rates.
- **The forward:** the SIM forwards every call to the one free US number included with LiveKit Cloud's free plan.
- **Cost:** you pay the forwarded leg, about Rs 2.5/min to the USA on Ncell.
- **Untested:** whether prepaid Ncell or NTC SIMs allow forwarding to an international number. **Test this on your SIM first.**

**Setup:**

1. **Install the LiveKit CLI** (`lk`) and log in:
   ```bash
   lk cloud auth
   ```
2. **Create a dispatch rule** that puts each caller in their own room. The worker registers without an agent name, so it joins new rooms automatically, and the rule needs no agent config:
   ```bash
   lk sip dispatch create --name nepali-agent-individual --individual call-
   # prints the rule ID, e.g. SDR_xxx
   ```
   Or as JSON (`lk sip dispatch create dispatch-rule.json`):
   ```json
   { "dispatch_rule": { "name": "nepali-agent-individual",
                        "rule": { "dispatch_rule_individual": { "room_prefix": "call-" } } } }
   ```
3. **Claim the free US number.** You can also use the dashboard: **Telephony → Phone Numbers**.
   ```bash
   lk number search --country-code US --limit 10
   lk number purchase --numbers +1XXXXXXXXXX
   ```
   Don't pass `--sip-dispatch-rule-id`. The rule from step 2 lists no numbers, so it is a catch-all that already applies to every number on the project, and LiveKit refuses to attach a catch-all rule through the number API (`... is a catch all dispatch rule`). `lk number list` shows `-` in the rule column; that's expected.

   `lk` can use the credentials in `application.yml` instead of `lk cloud auth`: export `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` before running it.
4. **Test** by dialling the +1 number from any phone with the worker running (`agent dev`/`start`, or the Oracle VM). The agent should greet you in Nepali.
5. **On the Nepali SIM, turn on forwarding** of all calls:
   - Dial `**21*+1XXXXXXXXXX#`. Some networks want `**21*001XXXXXXXXXX#`.
   - Cancel with `##21#`.
   - Test by calling the SIM from another Nepali phone.

**Limits and alternatives:**

- **Free-plan cap:** 50 inbound minutes a month on LiveKit's own numbers. It's a hard cap: calls fail until the next month.
- **More minutes:** forward instead to a Twilio US or Canada number (about $1.15/month) on a LiveKit SIP inbound trunk, which uses LiveKit's 1,000 free SIP minutes a month. The trunk JSON is in [`docs/research/telephony.md`](docs/research/telephony.md#scale-up-path-b-a-third-party-did-twilio-or-telnyx-on-a-livekit-sip-inbound-trunk).
- **Zero-cost fallback:** callers dial the US number directly (they pay international rates), or use the browser call page.
- **Avoid GSM gateway boxes with Nepali SIMs.** Police in Nepal seize these as "call bypass" equipment.
- With forwarding, the agent may see the SIM's number rather than the original caller's. To behave differently per caller, read the SIP participant attributes (such as `sip.phoneNumber`) in `agent/worker.py`'s entrypoint.
- Forwarded calls enter LiveKit in the US, which adds some latency.

## Configuration reference

Everything is configured in **`application.yml`**. The template, `application.example.yml`, lists every key with a comment, and a test keeps the two in sync. Each process reads only its own sections:

| Section | Read by | Keys |
|---|---|---|
| `livekit` | agent, web | `url`, `api_key`, `api_secret`. LiveKit project credentials. Not needed for `console`. |
| `groq` | agent | `api_key`; `model` (default `llama-3.3-70b-versatile`); `temperature` (0.6); `max_completion_tokens` (300); `reasoning_effort` (only for reasoning models, e.g. `low`). |
| `agent` | agent | `models_url` (default `http://localhost:9000`); `min_endpointing_delay` / `max_endpointing_delay` (0.6 / 3.0 s of silence before a turn ends); `max_call_duration_s` (900); `stt_timeout_s` / `tts_timeout_s` (10 / 15 s per request). |
| `web` | web | `host` (`127.0.0.1`), `port` (8080); `room_prefix` (`web-`); `token_ttl_s` (900); `access_code` (optional passcode, **quoted**); `public_domain` (hostname Caddy serves in the Oracle deployment, e.g. `my-voice.duckdns.org`). |
| `model_server` | server | `device` (`cuda`/`cpu`); `asr_model_path`, `tts_ckpt_path`, `tts_vocoder_path` (relative to the project root); `asr_decoder` (`rnnt` more accurate, `ctc` faster); `tts_voice` (`female` or `male`; default `female`, used when a request names no voice, e.g. phone calls); `tts_female_speed` / `tts_male_speed` (1.2 / 1.0; 1.0 is natural, 1.2 is 20 % faster, allowed 0.5–2.0); `tts_n_timesteps` (10), `tts_temperature` (0.667); `asr_min_audio_seconds` / `asr_max_audio_seconds` (0.15 / 60); `tts_max_chars` (600); `log_level`. |
| `shared` | all | `tts_sr` (**22050**, must match the TTS checkpoint; the server refuses to start otherwise, and the agent rejects audio with a different `X-Sample-Rate`); `models_api_key` (optional; when set, the server requires it as `X-API-Key` and the agent sends it). |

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
- Any key can be overridden by an environment variable with the same upper-case name, with the section prefix for `livekit`, `groq` and `web`: `GROQ_MODEL`, `LIVEKIT_URL`, `WEB_ACCESS_CODE`, `DEVICE`, `TTS_VOICE`, `MODELS_URL`, and so on.
- `APP_CONFIG=/path/to/other.yml` points all processes at a different file. `deploy_oracle.sh` also accepts it, resolving relative paths against your current directory.

## APIs

### Model server (`app/`, port 9000)

**`POST /v1/asr/transcribe?sr=<sample_rate>`**
- **Body:** raw little-endian 16-bit mono PCM (`application/octet-stream`).
- **`sr`:** sample rate of the body. One of 8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000; anything else is rejected with 400. The server resamples to 16 kHz.
- **Size limit:** at most `asr_max_audio_seconds` (default 60 s) of audio; larger bodies are rejected with 413 as soon as the limit is passed.
- **Response:** `{"text": "<Nepali transcript>"}`. Clips shorter than 0.15 s return `""`.

**`POST /v1/tts/synthesize`**
- **Body:** `{"text": "<Nepali text>", "voice": "female"}`. `voice` is optional (`female` or `male`); without it the server uses `model_server.tts_voice`, and an unknown voice returns 422. One sentence is ideal; the maximum is 600 characters. Markdown, links, emoji and symbols are stripped first, and text with nothing speakable returns an empty body.
- **Response:** raw 16-bit mono PCM at `TTS_SR`, with an `X-Sample-Rate` header.

**`GET /v1/health`** returns `200 {"status": "ready"}` once both models are loaded and warmed up, and `503 {"status": "loading"}` before that.

Errors are JSON: `{"error": "bad_audio" | "bad_text" | "payload_too_large" | "model_not_ready", "detail": "..."}`. When `shared.models_api_key` is set, every request needs it as `X-API-Key`.

### Call page (`web/`, port 8080)

- **`GET /api/config`** returns `{"access_code_required": bool, "livekit_configured": bool}`.
- **`POST /api/token`** takes an optional body `{"access_code"?: str, "participant_name"?: str (max 64)}` and returns `{"server_url", "participant_token", "room_name", "participant_identity"}` with `Cache-Control: no-store`.
  - Every call gets a new room `<room_prefix><12 hex>` and a new identity `caller-<8 hex>`.
  - The token can join only that room, publish only the microphone, and lasts `token_ttl_s`.
  - Errors: 401 `bad_access_code`, 422 `bad_request`, 503 `livekit_not_configured`.
- **`GET /api/health`** returns `{"status": "ok"}`.
- Everything else is the static page from `web/static/`.

## Testing

```bash
uv run ruff check . && uv run ruff format --check .
uv run pytest                      # unit tests: no GPU, no model files (fakes + respx mocks); includes web/
uv run pytest -m gpu               # real models on the GPU: TTS→ASR round trip, mean CER < 15%
uv run pytest tests/unit/test_api.py::test_synthesize_returns_pcm_at_tts_sr   # a single test
uv run python scripts/bench_models.py   # latency of the running model server (see Latency)
```

For conversation-level testing, keep 20 to 30 scripted calls covering short answers, long pauses mid-sentence, interruptions, "हो" and "अँ" acknowledgments, English words mixed into Nepali, numbers, and noisy environments. Phone audio (narrowband, compressed) is much harder for ASR than studio audio, so test real calls early.

| Metric | Target |
|---|---|
| End of speech to first audio | under 1.2 s on GPU (median), under 2 s (p95); about 2–3 s on the free CPU VM |
| False cut-offs (agent talks while user still speaking) | under 5% of turns |
| Interrupt stop time | under 300 ms |
| ASR word error rate on call-quality audio | track against your studio WER |

## Customization

### Persona and speaking style

Edit `INSTRUCTIONS` in `agent/prompts.py`. It already asks for 1 to 3 short sentences, no markdown, lists, emoji or symbols, and numbers written as words. The model server also strips markdown and symbols before synthesis as a safety net (`app/services/text.py`).

### Greeting

The greeting is `session.generate_reply(instructions=GREETING_INSTRUCTIONS)` at the end of the entrypoint. Replace it with `session.say("<fixed Nepali text>")` for a fixed greeting with no LLM latency.

### Voice and speed

The TTS checkpoint has two voices: `female` (speaker 0) and `male` (speaker 1). The mapping is in `common/voices.py`, and the server refuses to start if the checkpoint lacks a mapped speaker.

- **Default voice:** `model_server.tts_voice` is used when a request names no voice, which is always the case for phone calls.
- **Speed:** each voice has its own, `tts_female_speed` (1.2, the default) and `tts_male_speed` (1.0). 1.0 is the model's natural pace and 1.2 is 20 % faster; the allowed range is 0.5–2.0.
- **Call page:** callers pick Female or Male before or during a call, and the page remembers the choice. A change applies from the agent's next sentence.

### Different LLM

Change `groq.model` in `application.yml` (see the model table in [Configuration reference](#configuration-reference)), or swap `build_llm()` in `agent/worker.py` for another LiveKit LLM plugin. Test its Nepali quality first; small, fast models often write worse Nepali.

### Tools (function calling)

Add tools to the `Agent` (see the LiveKit Agents docs on `function_tool`). Say a short filler while a slow tool runs, and require spoken confirmation before any action with side effects.

### Turn-taking

LiveKit's turn-detection model does not cover Nepali, so this project uses VAD endpointing (`turn_detection="vad"`). To improve it:

- Raise `agent.min_endpointing_delay` if people get cut off mid-thought; lower it if replies feel slow.
- Make the delay adaptive using the transcript so far. Nepali is verb-final, so a transcript ending in a verb form (`छ`, `हो`, `थियो`) is likely complete, while one ending in a connector or postposition (`र`, `तर`, `को`, `मा`) is not.
- Longer term, train a small Nepali complete/incomplete text classifier.

### Call page look

The page is plain HTML/CSS/JS in `web/static/` with no build step: edit and reload. If you deploy behind the Caddyfile, keep its security policy in mind: no inline `<script>`/`<style>` blocks, scripts only from the same origin and jsDelivr, and fonts from Google Fonts.

## Latency

Model server timings (median per request, `scripts/bench_models.py`):

| Hardware | TTS, 39-char sentence (2.95 s audio) | ASR, 3 s clip |
|---|---|---|
| RTX 5060 Ti (GPU) | 60–100 ms | 45–110 ms |
| 4 desktop cores (Ryzen 7 7700) | 475 ms | 185 ms |
| 2 desktop cores / CPU Docker image | 810–940 ms | 300–345 ms |
| Oracle A1, 2 OCPU (estimate, measure on the VM) | 1.2–2.0 s | 0.5–0.9 s |

On CPU, the HiFi-GAN vocoder takes about 75 % of the TTS time. ONNX Runtime doesn't speed it up, and fewer `tts_n_timesteps` saves only about 17 %.

From the end of the caller's speech to the first agent audio:

| Stage | GPU | Free Oracle VM (CPU) |
|---|---|---|
| VAD endpointing (`min_endpointing_delay`) | 0.6 s | 0.6 s |
| ASR | 0.1 s | 0.5–0.9 s |
| Groq first token | 0.2–0.4 s | 0.2–0.4 s |
| TTS of the first sentence | 0.1 s | 0.5–2.0 s |
| **Total** | **≈1.1 s** | **≈2–3.8 s** |

**Decision rule** for CPU hosting: it is good enough when the median TTS time for the 39-character sentence is **at most 1.2 s** and the 3 s ASR clip **at most 0.6 s**. `scripts/bench_models.py` prints this verdict and exits 0 (OK) or 3 (too slow). It reads `agent.models_url` and `shared.models_api_key` like `smoke_tts.sh`; `MODELS_URL` and `MODELS_API_KEY` override them.

```bash
uv run python scripts/bench_models.py              # against agent.models_url
```

Otherwise latency is dominated by endpointing (tune `min_endpointing_delay`), the LLM's first token (use a non-reasoning model; `preemptive_generation` is on), and network distance between the agent and the model server.

## Deployment

The worker opens an outbound connection to LiveKit, so it needs no public IP or tunnel. General rules:

- **Model server:** never expose it to the internet. Keep it on a private network (the compose files don't publish its port), set `shared.models_api_key`, and put TLS in front if it crosses the internet.
- **Secrets:** keep `application.yml` readable only by its owner (`chmod 600`), or inject values as environment variables; they override the file. No `.env` files.
- **One worker per LiveKit project:** every registered worker can receive calls. Stop the local `agent dev` when a server is running.
- **Safety limits:** calls are capped at `agent.max_call_duration_s` (15 min). A public call page must have `web.access_code`.
- **Scaling:** each call is one agent job. Inference is serialized per model inside one server process, so a second simultaneous call roughly doubles latency. Measure before sharing the number widely.

### Running with Docker (GPU machine)

Images: `docker/Dockerfile.models` (GPU model server, `--extra models --extra cu128`), `docker/Dockerfile.agent` (CPU worker, `agent` extra only) and `docker/Dockerfile.web` (call page, `web` extra only). `.dockerignore` keeps `.venv`, model files and `application.yml` out of the build context.

Prerequisites: steps 4–6 and 8 (code, model files, `scripts/setup_vendor.sh`, `application.yml`), plus the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).

```bash
docker compose -f docker/docker-compose.yml up --build
```

- `application.yml` and the model files (`asr/`, `tts/`) are mounted read-only; they are not copied into the images.
- The model server is only reachable from the agent container; port 9000 is not published.
- The agent waits until the model server's health check passes.
- With **Podman**, generate the GPU device spec once with `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`, and run the model container with `--device nvidia.com/gpu=all`.

### Running the agent and model server on different machines

1. On the GPU machine, set `shared.models_api_key: some-long-random-string` in `application.yml` and bind to the network:
   ```bash
   uv run uvicorn app.main:app --host 0.0.0.0 --port 9000
   ```
   Only allow port 9000 from the agent machine (firewall or private network), and put TLS in front if it crosses the internet.
2. On the agent machine you only need the agent dependencies, not `vendor/` or a GPU:
   ```bash
   uv sync --frozen --extra agent
   ```
   In its `application.yml`, set `agent.models_url: http://<gpu-machine>:9000` and the same `shared.models_api_key`, then run `uv run python -m agent start`.

### Deploying without your PC (Oracle Cloud Always Free)

Everything runs on **one free arm64 VM**: the CPU model server, the agent worker, the call page, and Caddy for HTTPS. LiveKit Cloud and Groq stay as they are.

- **Cost:** $0.
- **Speed:** a reply takes about 2–3 s on 2 Ampere cores, against about 1 s on your GPU.
- **Why Oracle:** no free host offers an always-on GPU (comparison in [`docs/research/deployment.md`](docs/research/deployment.md)). If the CPU is too slow, the planned upgrade is a Modal GPU for the model server (see Roadmap).

The stack is `docker/compose.oracle.yml`:

| Service | Image | Notes |
|---|---|---|
| `models` | `docker/Dockerfile.models-cpu` (torch CPU wheels, espeak-ng 1.52) | Compose network only, never published. `DEVICE=cpu`, 2 torch threads, 4 GB memory cap. Health check allows 15 minutes for the first load on ARM. |
| `agent` | `docker/Dockerfile.agent` | `python -m agent start`. Starts once `models` is healthy. Gets more CPU weight than `models` instead of a hard cap, because a cap makes LiveKit think the worker is overloaded and refuse calls. |
| `web` | `docker/Dockerfile.web` | The call page and `/api/token`. Reachable only through Caddy. |
| `caddy` | `caddy:2` | Ports 80/443, automatic Let's Encrypt certificate for `web.public_domain`, 16 KB request-body cap, security headers (CSP, HSTS, `Permissions-Policy` allowing only the microphone). |

- **Config and models:** all four services read the same `application.yml` (mounted read-only, `chmod 600`), and the model files are mounted from `asr/` and `tts/`.
- **Restarts:** containers restart on failure and after a reboot.
- **No rate limiting:** the access code is what keeps strangers off your quota.

**1. Create the Oracle account (one time).**
- Sign up at <https://www.oracle.com/cloud/free/>. You need a **credit card**; prepaid, virtual and PIN-debit cards are refused. You are not charged as long as you stay within Always Free.
- Choose the **home region** carefully: Always Free VMs exist only there, and it can't be changed later. Pick **India West (Mumbai), `ap-mumbai-1`**, the closest to callers in Nepal. If Mumbai has no Ampere capacity, use **India South (Hyderabad), `ap-hyderabad-1`**, then **Singapore, `ap-singapore-1`**.

**2. Create the VM.** In the console go to **Compute → Instances → Create instance**.
- **Image:** Canonical Ubuntu 24.04.
- **Shape:** Ampere → VM.Standard.A1.Flex, **2 OCPU, 12 GB** memory (the current Always Free allowance).
- **Networking:** create a VCN with a public subnet and **assign a public IPv4 address**. Add your SSH public key.
- **"Out of host capacity":** try another availability domain, or retry at a different time of day. Upgrading the account to Pay As You Go keeps Always Free resources free and is reported to make capacity easier to get.

**3. Open ports 80 and 443 in the VCN.** Go to **Networking → Virtual cloud networks → (your VCN) → Security Lists → Default Security List → Add Ingress Rules**.
- Add source `0.0.0.0/0`, TCP, destination port `80`, then the same for `443`.
- Optionally add UDP `443` for HTTP/3.
- The VM's own iptables rules are handled by the provisioning script.

**4. Get a hostname.** Browsers only allow the microphone over HTTPS, so the page needs a name Caddy can get a certificate for:
- **DuckDNS** (stable name): sign in at <https://www.duckdns.org>, add a subdomain such as `my-voice`, and set its IP to the VM's public IP. The name is `my-voice.duckdns.org`.
- **sslip.io** (no signup): for IP `203.0.113.7` the name is `203-0-113-7.sslip.io`. It changes if the IP changes.

**5. Provision the VM (one time).**
```bash
scp scripts/provision_oracle.sh ubuntu@<vm-ip>:
ssh ubuntu@<vm-ip> 'sudo bash provision_oracle.sh'
```
- **What it does:**
  - Installs Docker and the compose plugin.
  - Opens 80/443 in iptables (Oracle's Ubuntu image rejects everything else).
  - Adds 4 GB of swap and turns on unattended security upgrades.
  - Creates `/srv/nepali_voice`.
- **Re-running** is safe.
- **Afterwards:** log out and back in so the `docker` group applies.

**6. Fill in `application.yml` on your PC.** Use the same `livekit` (LiveKit Cloud `wss://` URL) and `groq` values as now, and set:
```yaml
web:
  access_code: "a-long-passcode"        # required for this deployment; quote it, 8+ characters
  public_domain: my-voice.duckdns.org   # the hostname from step 4
shared:
  models_api_key: some-long-random-string   # recommended
```
- **LiveKit URL:** the browser connects to the same LiveKit Cloud URL the agent uses, so no separate public LiveKit URL is needed.
- **Device:** `model_server.device` can stay `cuda`, because the compose file sets `DEVICE=cpu`.

**7. Deploy.** From your PC, **in the repo root** (with `vendor/`, `asr/` and `tts/` in place):
```bash
cd /path/to/nepali_voice
scripts/deploy_oracle.sh ubuntu@<vm-ip>
```
The script refuses to run while any of these is true:
- a LiveKit or Groq key is still a placeholder;
- `livekit.url` is not `wss://`;
- `web.access_code` is unset, unquoted or shorter than 8 characters;
- `web.public_domain` is unset.

Otherwise it:
1. rsyncs the code, `vendor/` and the model files (checksum-based, so unchanged model files aren't re-sent);
2. copies `application.yml` with mode 600;
3. builds and starts the stack and waits until `models` is healthy;
4. runs a TTS → ASR round trip inside the compose network;
5. tries `https://<public_domain>/api/health`.

The first build on the VM compiles some packages and can take up to 30 minutes. If the final HTTPS check fails, the stack is still running, but the script exits with an error that lists the likely causes: DNS, the VCN 443 rule, or the certificate (see [Troubleshooting](#troubleshooting)). Fix the cause and re-run it.

**8. Measure.** Run the benchmark on the VM and apply the decision rule from [Latency](#latency):
```bash
ssh ubuntu@<vm-ip> 'cd /srv/nepali_voice && docker compose -f docker/compose.oracle.yml exec -T models python - < scripts/bench_models.py'
```

**9. Stop the worker on your PC.** While a local `python -m agent dev|start` is running, some calls will go to your PC instead of the VM.

**10. Use it.** Open `https://<public_domain>` on your phone or any browser, enter the access code, and call. For phone calls, the LiveKit number and dispatch rule from [Phone calls from Nepal](#phone-calls-from-nepal) need no change: the VM's worker joins those rooms like any other.

**Day to day** (on the VM, in `/srv/nepali_voice`, with `C="docker compose -f docker/compose.oracle.yml"`):
- **Update:** change things on your PC and re-run `scripts/deploy_oracle.sh ubuntu@<vm-ip>`. It only rebuilds what changed. A changed `application.yml` recreates the containers, which reloads the models.
- **Logs:** `$C logs -f --tail=100 agent` (or `models`, `web`, `caddy`). Logs are rotated at 3 × 10 MB per container.
- **Status / restart:** `$C ps`, `$C restart agent`. Stop everything with `$C down`. Reboots need no action.
- **Keep it loaded:** Oracle can reclaim an Always Free VM that stays under 20 % CPU, network *and* memory use for 7 days. The loaded models keep memory above that.

**How the pieces work (read this before changing the scripts or compose file):**
- **Firewall.** Oracle's Ubuntu images end the iptables `INPUT` chain with a `REJECT` rule, so ports 80/443 need `ACCEPT` rules placed *before* it, and also ingress rules in the VCN security list (step 3). `provision_oracle.sh` inserts them into `/etc/iptables/rules.v4` directly and disables iptables-persistent's autosave. It does not call `netfilter-persistent save`, because that would also persist Docker's own chains.
- **Caddy site address.** `docker/Caddyfile` defines the shared site config as a `nepali_voice` snippet and imports `/etc/caddy/site.caddy`. On the VM, `deploy_oracle.sh` renders that file from `web.public_domain` into `docker/caddy-site.caddy`, which is git-ignored and excluded from rsync. The script rewrites the file in place (same inode) so the running container's bind mount sees the change, and reloads Caddy only when the content changed. To change the domain, edit `application.yml` and re-deploy; don't hard-code the domain in the Caddyfile.
- **Caddy security policy.** The CSP only allows same-origin scripts, jsDelivr and Google Fonts, with no inline `<script>`/`<style>` (see [Call page look](#call-page-look)).
- **CPU weights, not caps.** LiveKit's worker measures its load against its cgroup's `cpu.max`. With a `cpus:` quota it hits its 0.7 `load_threshold` early and refuses calls. `compose.oracle.yml` therefore uses `cpu_shares` (agent 2048, models 512), so the agent wins under contention.

### On-demand on AWS EC2 (wake page + auto-stop)

The same stack runs on an AWS EC2 VM (Free plan credit; `m7i-flex.large`, 2 vCPU / 8 GB, Ubuntu 24.04 x86, 30 GB gp3, an Elastic IP, and a security group allowing SSH from your IP plus HTTP/HTTPS). Set it up with the steps above: `provision_oracle.sh` and `deploy_oracle.sh` work unchanged on amd64, and the security group takes the place of the VCN rules. Use `<elastic-ip-with-dashes>.sslip.io` as `web.public_domain`.

EC2 bills by the hour, so the VM only runs while it is used:

- **Wake page** (`wake/lambda_function.py`): an AWS Lambda with a public Function URL. It asks for the access code, starts the VM, waits until the call page's `GET /api/ready` answers 200, then forwards to the call page with the code filled in. A cold start takes about 1–2 minutes. `/api/ready` (`web.ready_urls`) needs both the agent's worker health on `:8081` (200 once registered with LiveKit) and the model server's `/v1/health` (200 once loaded): after a reboot Docker starts all containers at once, so `depends_on` ordering does not apply and neither implies the other. Measured: about 30 s from the wake request to the server running, plus the model load.
- **Auto-stop** (`scripts/idle_stop.sh`, run every minute by a systemd timer): powers the VM off after 15 idle minutes. Activity means a call in progress (the agent's `/worker` `active_jobs`), an SSH login, or a deploy running. Booting resets the clock. EC2's default shutdown behaviour, *stop*, turns the poweroff into a stopped instance; `deploy_wake.sh` refuses to continue if it is set to *terminate*.

Setup, once:

1. Deploy the stack with `scripts/deploy_oracle.sh <host>`.
2. Turn on auto-stop: `ssh <host> 'sudo bash /srv/nepali_voice/scripts/install_autostop.sh'` (optional argument: idle minutes).
3. In the AWS console, open **CloudShell** in the VM's region, upload `scripts/deploy_wake.sh` and `wake/lambda_function.py` (Actions → Upload file), and run `bash deploy_wake.sh <instance-id> https://<public_domain>`. It asks for the access code (stored only as a SHA-256 hash), creates an IAM role allowed to start only that instance, and prints the wake page URL. Re-run it to update the code or the access code.
4. Bookmark the wake page URL and use it instead of the call page's address.

Turn auto-stop off with `sudo systemctl disable --now nepali-voice-idle.timer`; watch it with `journalctl -u nepali-voice-idle -f`. A stopped VM still pays for its disk and Elastic IP (a few dollars a month).

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Server fails at startup: "checkpoint expects 184 symbols" | The Matcha patch is not applied. Run `scripts/setup_vendor.sh`. |
| Server fails at startup: `TTS_SR=… but the TTS checkpoint was trained at …` | Set `shared.tts_sr: 22050`. |
| `phonemizer` / espeak errors | Install `espeak-ng`. |
| TTS sounds wrong after moving to a new machine or image | espeak-ng version differs (1.52 expected). Re-run the TTS→ASR check. |
| `uv sync` error: extras `cpu` and `cu128` are incompatible | Expected with `--all-extras`. Use one of the step 7 commands. |
| `uv sync --extra models` installs CUDA packages on a CPU box | Add `--extra cpu`. |
| `error: missing groq.api_key ...` at startup | Fill in that key in `application.yml` (values starting with `YOUR_` count as unset). |
| `python -m web` refuses to start: "quote it in application.yml" | `web.access_code` is an unquoted number. Write `access_code: "1234"`. |
| Call page: "LiveKit is not configured" (503) | Fill in the `livekit:` section, then restart `python -m web`. |
| Call page: microphone blocked or "insecure origin" | Open it via `http://localhost:8080` or over `https://`. Other devices need HTTPS. |
| Call page: "the agent did not join" after 15 s | The worker isn't running (`python -m agent dev`), or it's connected to a different LiveKit project than `livekit.url`. |
| Call page: "Tap to enable sound" | The browser blocked autoplay. Tap it once. |
| Agent joins but never speaks | Check `groq.api_key`, the worker logs (a Groq `429` means you hit the free-tier rate limit), and `scripts/smoke_tts.sh`. |
| `TTS server returns … Hz but agent TTS_SR=…` | `tts_sr` differs between agent and server. |
| ASR returns empty text | Audio shorter than 0.15 s, or the wrong `sr` query param. |
| ASR returns 400 `unsupported sample rate` | Send audio at a standard rate (8–48 kHz list in [APIs](#apis)). |
| TTS errors after ~10 s on long sentences | Raise `agent.tts_timeout_s` (default 15 s). |
| Agent cuts the caller off | Increase `agent.min_endpointing_delay`. |
| Echo, or the agent hears itself (console mode) | Use headphones. |
| Phone call does not reach the agent | The dispatch rule isn't attached to the number, no worker is running, the 50 free minutes are used up, or `livekit.url` points at another project. |
| Some calls hit the PC instead of the VM | A local `agent dev/start` is still registered. Stop it. |
| Oracle: "Out of host capacity" | Try another availability domain or time of day, or upgrade to Pay As You Go (Always Free stays free). |
| Deploy: "cannot ssh to …" | Wrong IP, user (`ubuntu`) or SSH key. Test `ssh ubuntu@<vm-ip>` yourself. |
| Deploy: "/srv/nepali_voice is missing or not writable" | Run `provision_oracle.sh` on the VM first (step 5). |
| Deploy: "the stack is running on the VM, but https://… did not answer" | DNS doesn't point at the VM yet, TCP 80/443 is missing in the VCN security list, or the certificate isn't issued yet. Check `$C logs caddy`, fix it and re-run. |
| Deploy aborts with `models` unhealthy on the first run | The first model load on ARM took longer than the 15-minute start period. Check `$C logs models`, then re-run `deploy_oracle.sh`. |
| NeMo import errors after changing dependencies | Keep the constraints in `pyproject.toml` (`numpy<2`, `huggingface-hub==0.23.2`, `transformers<4.45`, `lightning<2.6`, `pyarrow<21`, torch 2.11). |

## Known limitations

**Model and conversation**
- ASR is non-streaming, so transcription starts only after the caller stops speaking.
- TTS is synthesized sentence by sentence, not token by token.
- VAD-based turn detection is simple and can mis-time turns in a language with many mid-sentence pauses.
- The ASR often drops chandrabindu (ँ) and writes numbers as digits. That's harmless for the LLM, but relevant if transcripts are stored.
- Speakerphone calls can be rough (no echo handling beyond the transport's).
- Code-switching between Nepali and English depends on both models.

**Open QA findings (not fixed yet)**
- `web/`:
  - **Tokens allow `can_publish_data`,** so a caller with a modified client could send typed text to the LLM.
  - **There is no request-size limit without Caddy.**
  - **The microphone prompt appears before the access code is checked.**
  - **Unknown `/api/*` routes return a plain 404.**
- `scripts/bench_models.py`:
  - **`--runs 0` crashes.**
  - **Its verdict says "CPU OK" even when run against a GPU server.**

## Roadmap

- [ ] Fix the remaining QA findings above (`web/` hardening, `bench_models.py`).
- [ ] First deploy to Oracle Cloud, and measure CPU latency on Ampere cores.
- [ ] Test Nepali SIM forwarding to the LiveKit number.
- [ ] Shorter first TTS chunk (split at `,` `।` `?`) to cut 0.5–1 s of latency on CPU.
- [ ] Optional GPU model server on Modal ($30/month free credits, scale to zero) with wake-up pings.
- [ ] Adaptive, transcript-aware endpointing for Nepali.
- [ ] Streaming ASR with partial transcripts.
- [ ] Backchannel and filler audio ("हो", "अँ", "एक छिन है...") from a pre-generated clip library.
- [ ] Tool calling (weather, reminders, search, document Q&A).
- [ ] 8 kHz telephony augmentation to improve ASR on phone audio.
- [ ] Per-call logging with consent, and a regression suite built from real calls.
- [ ] A lighter or fine-tuned vocoder (HiFi-GAN is about 75 % of CPU TTS time).
- [ ] Turn-taking predictor trained on collected two-channel Nepali conversations.

## Privacy, consent, and safety

- Tell callers at the start of the call if audio or transcripts are recorded or stored, and obtain consent before using them for training.
- Do not log or retain more data than you need. Store recordings and transcripts securely and set a retention period.
- Do not collect sensitive personal information in the demo (national ID, bank details, passwords); the system prompt also tells the agent not to ask for it.
- If you add tools that take actions (payments, bookings, messages), require explicit spoken confirmation and keep an audit log.
- Treat the LLM's output as untrusted when it triggers actions, and validate tool arguments in code.

## Cost notes

| Item | Free allowance (Nov 2026) | Notes |
|---|---|---|
| LiveKit Cloud (Build plan) | 5,000 WebRTC participant-minutes, 1 US number with **50 inbound minutes**, 1,000 third-party SIP minutes | Hard caps on the free plan. |
| Groq | Free tier, rate limited | A busy line needs a paid plan. |
| Oracle Cloud Always Free | 2 OCPU / 12 GB ARM VM, 10 TB egress | $0. Needs a credit card for verification. |
| Nepali SIM forwarding | none | About Rs 2.5/min (Ncell) to the US number, paid by the SIM owner. |
| Modal (optional GPU) | $30/month credits (~45 T4-hours) | Only if you add the GPU upgrade. |

Calls are capped at `agent.max_call_duration_s`, and a public page needs `web.access_code`. Review LiveKit's and Groq's current pricing before sharing the number publicly.

## Research notes

- [`docs/research/telephony.md`](docs/research/telephony.md): every provider checked for +977 numbers, the SIM-forwarding plan, LiveKit SIP trunk and dispatch JSON, and legal risks in Nepal.
- [`docs/research/deployment.md`](docs/research/deployment.md): free hosting options compared, CPU benchmarks, arm64 compatibility, and the Oracle and Modal architectures.

## License

No license has been chosen for this repository yet. Until a `LICENSE` file is added, all rights are reserved: you can read the code and fork it on GitHub, but ask the author before you reuse or redistribute it.

The third-party parts keep their own licenses:

| Component | License |
|---|---|
| [Matcha-TTS](https://github.com/shivammehta25/Matcha-TTS) | MIT |
| [HiFi-GAN](https://github.com/jik876/hifi-gan) | MIT |
| [AI4Bharat's NeMo fork](https://github.com/AI4Bharat/NeMo) | Apache-2.0 |
| [AI4Bharat IndicConformer (Nepali)](https://huggingface.co/ai4bharat/indicconformer_stt_ne_hybrid_ctc_rnnt_large), the base ASR model | MIT |

Check these, and the licenses of the training datasets, before any commercial use.
