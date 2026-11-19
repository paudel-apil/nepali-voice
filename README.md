# Nepali Voice Agent

Call a phone number and have a natural spoken conversation in Nepali with an LLM.

This project connects a custom Nepali ASR model and a custom Nepali TTS model to an LLM through [LiveKit Agents](https://docs.livekit.io/agents/), and exposes the result over a LiveKit phone number (SIP), a browser, or your local microphone.

```
 Caller's phone
       │  (PSTN)
       ▼
 LiveKit phone number ──► SIP dispatch rule ──► room "call-xxxx"
                                                     │
                                                     ▼
                                          Agent worker (agent.py)
                                   ┌─────────────────────────────────┐
   caller audio ─────────────────► │ Silero VAD                      │
                                   │   └► NepaliSTT ──HTTP──► your ASR│
                                   │ LLM (Anthropic, streaming)      │
   caller hears ◄───────────────── │ NepaliTTS ──HTTP──► your TTS    │
                                   └─────────────────────────────────┘
                                          ▲                ▲
                                          └── models_server.py (FastAPI) ──┘
```

---

## Table of contents

1. [Features](#features)
2. [How it works](#how-it-works)
3. [Project structure](#project-structure)
4. [Prerequisites](#prerequisites)
5. [Installation](#installation)
6. [Configuration](#configuration)
7. [Model server API contract](#model-server-api-contract)
8. [Running](#running)
9. [Connecting a phone number](#connecting-a-phone-number)
10. [Customization](#customization)
11. [Latency tuning](#latency-tuning)
12. [Testing and evaluation](#testing-and-evaluation)
13. [Deployment](#deployment)
14. [Troubleshooting](#troubleshooting)
15. [Known limitations](#known-limitations)
16. [Roadmap](#roadmap)
17. [Privacy, consent, and safety](#privacy-consent-and-safety)
18. [Cost notes](#cost-notes)
19. [License](#license)

---

## Features

- Spoken Nepali conversation over a real phone number, a browser, or the local console.
- Bring-your-own models: any Nepali ASR and TTS that can be reached over HTTP.
- Streaming LLM output split into sentences, so speech starts before the full reply is written.
- Barge-in: the caller can interrupt, and the agent stops speaking.
- Speculative response generation (`preemptive_generation`) to hide LLM latency.
- Models run in a separate service, so the agent worker stays light and models can live on a GPU machine.
- Same agent code serves phone, web, and mobile clients.

## How it works

1. **Call arrives.** The caller dials the LiveKit number. A dispatch rule places the call in a new room and the agent worker joins it automatically.
2. **Voice activity detection.** Silero VAD finds where the caller starts and stops speaking.
3. **ASR.** `NepaliSTT` wraps your ASR as a LiveKit STT plugin. It is non-streaming, so it is wrapped in `stt.StreamAdapter`, which uses the VAD to cut audio into utterances and sends each one to `POST /transcribe`.
4. **LLM.** The transcript goes to the LLM (Anthropic by default) with a spoken-style system prompt. Tokens stream back.
5. **TTS.** `NepaliTTS` wraps your TTS as a LiveKit TTS plugin. LiveKit splits the streaming LLM text into sentences and calls `POST /synthesize` for each one, then plays the audio into the room.
6. **Interruptions.** If the caller speaks while the agent is talking, LiveKit cancels the current speech and listens.

## Project structure

```
.
├── agent.py            # LiveKit agent: custom STT/TTS plugins, session setup, prompt
├── models_server.py    # FastAPI service wrapping your ASR and TTS models
├── requirements.txt    # Python dependencies
├── .env.local          # Secrets and endpoints (do not commit)
└── README.md
```

`requirements.txt`:

```
livekit-agents[silero,anthropic]
python-dotenv
httpx
numpy
fastapi
uvicorn
```

Add your own ASR/TTS dependencies (for example `torch`, `nemo_toolkit`, or `matcha-tts`) to the environment that runs `models_server.py`. The agent worker does not need them.

## Prerequisites

- Python 3.10 or newer.
- A [LiveKit Cloud](https://cloud.livekit.io) account and project (or a self-hosted LiveKit server with SIP configured).
- An Anthropic API key (or another LLM supported by a LiveKit plugin; see [Customization](#customization)).
- Your Nepali ASR and TTS models, runnable from Python.
- A GPU is recommended for the model server. The agent worker itself runs fine on CPU.
- Optional: the LiveKit CLI (`lk`) for managing SIP trunks and dispatch rules from a terminal.

## Installation

```bash
git clone <your-repo-url> nepali-voice-agent
cd nepali-voice-agent

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Implement the two stubs in `models_server.py`:

```python
def asr_transcribe(audio_f32, sr) -> str: ...       # mono float32 at sample rate sr -> Nepali text
def tts_synthesize(text) -> np.ndarray: ...         # Nepali text -> mono float32 at TTS_SR
```

Load your models once at import time (outside the request handlers) and run a dummy transcription and synthesis at startup so the first real call is not slow.

## Configuration

Create `.env.local` in the project root:

```
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=<key>
LIVEKIT_API_SECRET=<secret>
ANTHROPIC_API_KEY=<key>
```

| Setting | Where | Description |
|---|---|---|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | `.env.local` | LiveKit project credentials (project settings in the LiveKit dashboard). |
| `ANTHROPIC_API_KEY` | `.env.local` | Used by the LLM plugin. |
| `MODELS_URL` | `agent.py` | Base URL of the model server. Default `http://localhost:9000`. |
| `TTS_SR` | `agent.py` and `models_server.py` | TTS output sample rate. **Must be identical in both files.** |
| `INSTRUCTIONS` | `agent.py` | System prompt (persona and speaking style). |
| `min_endpointing_delay` | `agent.py` | Seconds of silence before the turn is considered finished. |
| `LLM model` | `agent.py` | Model name passed to `anthropic.LLM(...)`. |

Never commit `.env.local`. Add it to `.gitignore`.

## Model server API contract

The agent talks to your models over two HTTP endpoints. If your models are already served elsewhere, keep these shapes (or edit the two small plugin classes in `agent.py`).

### `POST /transcribe?sr=<sample_rate>`

- **Request body:** raw little-endian 16-bit mono PCM bytes (`application/octet-stream`).
- **Query param `sr`:** sample rate of the audio, such as `16000`, `24000`, or `48000`. Resample inside the service to whatever your ASR expects.
- **Response:** `{"text": "<Nepali transcript>"}`

### `POST /synthesize`

- **Request body:** `{"text": "<Nepali text>"}`
- **Response:** raw 16-bit mono PCM at `TTS_SR` (`application/octet-stream`).

Run it:

```bash
uvicorn models_server:app --host 0.0.0.0 --port 9000
```

Quick manual check:

```bash
curl -s -X POST "http://localhost:9000/synthesize" \
  -H "Content-Type: application/json" \
  -d '{"text":"नमस्ते, तपाईंलाई कस्तो छ?"}' --output out.pcm

# play it (set the rate to your TTS_SR)
ffplay -f s16le -ar 22050 -ac 1 out.pcm
```

## Running

Open two terminals, both with the virtualenv active.

**Terminal 1: model server**

```bash
uvicorn models_server:app --port 9000
```

**Terminal 2: agent**

Pick one of the modes:

| Command | What it does |
|---|---|
| `python agent.py console` | Talk to the agent through your laptop mic and speakers. No LiveKit server or phone needed. Use headphones. |
| `python agent.py dev` | Connects the worker to LiveKit Cloud with auto-reload. Use this for the Agents Playground in the browser and for real phone calls. |
| `python agent.py start` | Production mode, no auto-reload. |

Recommended order for the first run:

1. `console` mode to verify ASR, LLM, and TTS work together.
2. `dev` mode and test from the LiveKit dashboard's Agents Playground.
3. Add the phone number and call it.

## Connecting a phone number

1. In the LiveKit dashboard, open **Telephony → Phone Numbers → Buy number**. Check which countries and number types your plan offers.
2. Create a **dispatch rule** for that number. Use an "individual" rule so each call gets its own room (for example with the prefix `call-`). With no explicit agent name configured, your running worker is dispatched to the room automatically.
3. Keep `python agent.py dev` (or `start`) running.
4. Dial the number.

Notes:

- If the number is outside Nepal, the caller pays international rates. For demos, use a calling app or SIP softphone, or test through the browser Playground.
- Trial or free-tier telephony may limit who can call or how many minutes you get. Check the LiveKit docs for current limits.
- The CLI alternative for dispatch rules is `lk sip dispatch create <rule.json>`. See the LiveKit telephony docs for the current JSON format.
- To make the agent behave differently per caller, read the SIP participant attributes (such as `sip.phoneNumber`) in the entrypoint.

## Customization

### Persona and speaking style

Edit `INSTRUCTIONS` in `agent.py`. Good spoken-style prompts:

- Ask for 1 to 3 short sentences.
- Forbid lists, markdown, emojis, and special symbols, because the TTS will mispronounce or read them aloud.
- Ask for numbers and dates written in a way that is easy to speak, or normalize them in code before TTS.

### Greeting

The greeting comes from `session.generate_reply(instructions=...)` at the end of the entrypoint. Replace it with `session.say("<fixed Nepali text>")` for a fixed, zero-LLM-latency greeting.

### Different LLM

Swap `anthropic.LLM(...)` for another LiveKit LLM plugin (OpenAI, Google, a local model through an OpenAI-compatible server, and so on). Test its Nepali output quality first. Small, fast models often write worse Nepali.

### Tools (function calling)

Add tools to the `Agent` so the voice can do things (weather, reminders, search, bookings). See the LiveKit Agents docs on tools (`function_tool`). Say a short filler while a slow tool runs, and require spoken confirmation before any action with side effects.

### Turn-taking

LiveKit's built-in turn-detection model does not cover Nepali, so this project uses VAD-based endpointing (`turn_detection="vad"`). To improve it:

- Raise `min_endpointing_delay` if people get cut off mid-thought. Lower it if replies feel slow.
- Make the delay adaptive, using the transcript so far. Nepali is verb-final, so a transcript ending in a verb form (`छ`, `हो`, `थियो`) is likely complete, while one ending in a connector or postposition (`र`, `तर`, `को`, `मा`) is not.
- Longer term, train a small Nepali complete/incomplete text classifier.

## Latency tuning

Expect roughly 1.5 to 2.5 seconds per turn at first. The main contributors and fixes:

| Stage | Fix |
|---|---|
| Endpointing delay | Tune `min_endpointing_delay`; adaptive endpointing. |
| ASR | Keep the model warm on GPU; use shorter utterance buffers; move to streaming (chunked) decoding. |
| LLM first token | Use a fast model, short spoken answers, `preemptive_generation=True`. |
| TTS first audio | Warm the model at startup; keep sentences short; synthesize the first sentence in smaller pieces. |
| Network | Run the model server close to the agent worker (same machine or region). |

To measure, log timestamps for end of speech, ASR done, first LLM token, TTS request, and first audio played, and look at the breakdown per turn.

## Testing and evaluation

- **Console mode** for fast iteration on prompts and models.
- **Agents Playground** for browser testing with good audio.
- **Real phone calls** for narrowband, compressed audio. Phone audio is much harder for ASR than studio audio, so test it early and record failures (with consent).
- **A scripted test set:** keep 20 to 30 conversations covering short answers, long pauses mid-sentence, interruptions, "हो" and "अँ" acknowledgments, English words mixed into Nepali, numbers, and noisy environments.

Suggested metrics:

| Metric | Target |
|---|---|
| End of speech to first audio | under 1.2 s (median), under 2 s (p95) |
| False cut-offs (agent talks while user still speaking) | under 5% of turns |
| Interrupt stop time | under 300 ms |
| ASR word error rate on call-quality audio | track against your studio WER |

## Deployment

The worker opens an outbound connection to LiveKit, so it needs no public IP or tunnel.

- **Model server:** run on a GPU machine. Do not expose it to the public internet without authentication. Put it on a private network, or add an API key header check and TLS.
- **Agent worker:** run `python agent.py start` under a process manager such as systemd or Docker. Run one or more workers; LiveKit load-balances jobs across them.
- **Secrets:** use your platform's secret store instead of `.env.local` in production.
- **Scaling:** each call uses one agent job. Concurrent calls mean concurrent requests to your model server, so measure how many simultaneous ASR and TTS calls your GPU handles before sharing the number widely.
- **Safety limits:** set a maximum call duration so a stuck or abusive call cannot run up costs.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Agent joins but never speaks | The LLM call or TTS endpoint is failing. Check the worker logs and test `/synthesize` with `curl`. |
| Speech sounds too fast, slow, or garbled | `TTS_SR` in `agent.py` does not match the real output sample rate of your TTS. |
| ASR returns empty text | Check the `sr` query param handling and resampling in the model server. Confirm the audio is 16-bit PCM. |
| First reply is very slow | Cold models. Warm up ASR and TTS at server startup. |
| Agent cuts the caller off | Increase `min_endpointing_delay` or implement adaptive endpointing. |
| Agent keeps talking after interruption | Check `allow_interruptions=True` and that the VAD is loaded in `prewarm`. |
| Echo or the agent hears itself (console mode) | Use headphones. Phone calls are far less affected. |
| Call does not reach the agent | Check the dispatch rule is attached to the number, the worker is running in `dev` or `start`, and `LIVEKIT_URL` matches the project. |
| Import or signature errors | LiveKit Agents changes quickly. Check your installed version against the current docs for `stt.STT`, `tts.TTS`, `ChunkedStream`, and `AgentServer`. |
| Wrong characters spoken, symbols read aloud | Strip markdown and normalize numbers and punctuation before synthesis. |

## Known limitations

- ASR is non-streaming, so transcription starts only after the caller stops speaking.
- TTS is synthesized sentence by sentence, not token by token.
- VAD-based turn detection is simple and can mis-time turns in a language with many mid-sentence pauses.
- No echo handling beyond what the transport provides, so speakerphone calls can be rough.
- Free or trial telephony tiers may restrict numbers, countries, and minutes.
- Code-switching between Nepali and English depends on both of your models.

## Roadmap

- [ ] Adaptive, transcript-aware endpointing for Nepali.
- [ ] Streaming ASR with partial transcripts.
- [ ] Backchannel and filler audio ("हो", "अँ", "एक छिन है...") from a pre-generated clip library.
- [ ] Tool calling (weather, reminders, search, document Q&A).
- [ ] 8 kHz telephony augmentation to improve ASR on phone audio.
- [ ] Per-call logging with consent, and a regression suite built from real calls.
- [ ] Turn-taking predictor trained on collected two-channel Nepali conversations.
- [ ] Explore full-duplex (Moshi-style) modeling once enough conversational data exists.

## Privacy, consent, and safety

- Tell callers at the start of the call if audio or transcripts are recorded or stored, and obtain consent before using them for training.
- Do not log or retain more data than you need. Store recordings and transcripts securely and set a retention period.
- Do not collect sensitive personal information in the demo (national ID, bank details, passwords).
- If you add tools that take actions (payments, bookings, messages), require explicit spoken confirmation and keep an audit log.
- Treat the LLM's output as untrusted when it triggers actions, and validate tool arguments in code.
- Add guardrails to the system prompt for topics you do not want the agent to handle (medical, legal, financial advice).

## Cost notes

Costs come from four places: LiveKit (telephony minutes and agent or room usage), the LLM (per token), the GPU running your models, and the caller's phone charges if the number is international. A few demo calls cost very little, but set a maximum call length and review LiveKit's and your LLM provider's current pricing before sharing the number publicly.

## License

Add your license here (for example MIT or Apache-2.0). Check the licenses of the datasets and base models behind your ASR and TTS before any commercial use.
