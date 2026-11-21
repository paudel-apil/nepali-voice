# Deployment research: running the Nepali voice agent 24/7 without the home PC

Researched 2026-11-21 by Agent-4. Free-tier facts come from vendor pages fetched on that date (linked inline and in [Sources](#sources)). Benchmarks were run on the dev box (AMD Ryzen 7 7700, torch 2.11.0+cu128 forced onto the CPU) by pinning the model server to 1, 2 and 4 cores. Nothing has been deployed or bought.

## TL;DR

- **The model server runs fine on a CPU, but it is slow.** It needs about **2.3 GB of RAM** at peak, takes about 16–19 s from start to ready, and needs about 0.8 GB of model files on disk. On **2 desktop-class cores**, one reply sentence of TTS takes **0.8–1.7 s** and a 3 s ASR clip takes **0.33 s**. HiFi-GAN takes about **75 % of the TTS time**, and ONNX Runtime did not speed it up (805 vs 828 ms). Free cloud vCPUs are slower than these cores. On a free CPU host, expect **about 2–3 s from the end of the caller's speech to the first audio**, against about 1.1 s on the GPU. That is fine for a demo but noticeably laggy.
- **Nothing gives a free, always-on GPU.** Kaggle and Colab are not 24/7 services. HF ZeroGPU supports only Gradio and Python 3.10/3.12 and has a 5-minute daily quota. HF free CPU Spaces now need PRO ($9/mo) for Docker. Fly.io and Railway no longer have a real free tier. Render and Koyeb free instances have 512 MB of RAM, which is too small.
- **Primary recommendation: one Oracle Cloud Always Free Ampere A1 VM (arm64) running all three processes with Docker Compose.** Oracle cut the Always Free allowance to **2 OCPU / 12 GB** in June 2026 (was 4/24). It costs **$0**, has no cold starts, and egress is 10 TB/month. It needs a **credit card for identity verification**, and A1 capacity in popular regions is often "out of host capacity". The web page gets HTTPS through Caddy, with Let's Encrypt and a free DuckDNS or sslip.io hostname. The model server is never exposed outside the VM.
- **Upgrade path, and fallback if Oracle is too slow or refuses the card:** move only the model server to **Modal** on a T4 or L4 GPU. It scales to zero, and the **$30/month free credits** buy about 45 GPU-hours a month. The agent talks to it over HTTPS with `models_api_key`. Cold starts (an estimated 20–40 s) need a wake-up ping when a call starts. If there is no Oracle VM, the agent can go to **LiveKit Cloud agent hosting**, which is free on the Build plan with 1 deployment. Its 10–20 s cold start after idle is acceptable for the browser but poor for phone calls.
- **What Agent-6 has to build:** split the torch index into CPU and CUDA extras in `pyproject.toml` (the hard pin to the `cu128` index is the blocker), add `docker/Dockerfile.models-cpu` (multi-arch), `docker/compose.oracle.yml` with Caddy, `scripts/deploy_oracle.sh`, `scripts/bench_models.py`, and a health-check-driven restart. Optionally add `deploy/modal_app.py` for the GPU hybrid. Details are in [Implementation tasks](#implementation-tasks-for-agent-6).

---

## 1. What the system needs (measured)

| Item | Value | How measured |
|---|---|---|
| ASR model `asr/indicconformer_ne_full_ft.nemo` | 499 MB (523,182,080 B) | `du -sh asr`, `ls -l` |
| TTS `tts/last.ckpt` + vocoder `tts/hifigan_univ_v1` | 293 MB (251 MB + 56 MB) | `du -sh tts` |
| Current `.venv` (CUDA build) | 8.1 GB, of which `nvidia/*` is 4.2 GB and `torch` is 1.6 GB | `du -sh` |
| Expected CPU-only image | about 2.5–3.5 GB (no `nvidia-*` wheels; CPU torch is about 200 MB) | estimate |
| Model server RSS on CPU after load | **2.09–2.21 GB** | `/proc/<pid>/status` VmRSS |
| Model server **peak** RSS after the benchmark | **2.19–2.35 GB** (VmHWM) | `/proc/<pid>/status` VmHWM |
| Model server cold start, process start → `/v1/health` ready (imports + load + warm-up) | **15–19 s** on a fast desktop (expect 30–60 s on a cloud ARM vCPU) | timed |
| Agent worker | No torch. Silero VAD, plus `num_idle_processes = cpu_count` job processes in production (`livekit/agents/worker.py:307`). Estimated at 0.5–1 GB; not measured, because `start` would register with the real LiveKit project. | code reading |
| Web | Small FastAPI app; under 100 MB | estimate |

The total is about 3–4 GB of RAM and about 2 dedicated cores for one call at a time. Any host with 512 MB–1 GB of RAM (Render, Koyeb, Railway free, GCP e2-micro, Oracle AMD micro) can run the **agent** or **web** at most, never the model server.

## 2. CPU benchmark

Setup: `CUDA_VISIBLE_DEVICES="" DEVICE=cpu MODELS_API_KEY=benchkey OMP_NUM_THREADS=N taskset -c <cpus> .venv/bin/uvicorn app.main:app --port 9100`. The server was killed after each run, and nothing was left running on 9100 or 9101. The client was httpx in a loop: 1 warm-up request, then 6 timed requests per row, reporting the median. The ASR clip was 3.0 s of TTS output resampled to 16 kHz or 48 kHz. The ASR transcript was correct in every run: `आज काठमाडौँको मौसम अलि चिसो छ`. The scripts are in the scratchpad (`bench.py`, `run_bench.sh`); task T6 turns them into `scripts/bench_models.py`.

### Request latency (median ms; min–max in brackets)

| Config (Zen 4 @ ≤5.4 GHz) | TTS, 39 chars → 2.95 s audio | TTS, 48 chars → 3.46 s | TTS, 72 chars → 5.77 s | ASR, 3 s @16 kHz | ASR, 3 s @48 kHz | Peak RSS |
|---|---|---|---|---|---|---|
| GPU RTX 5060 Ti (README) | 60–100 | 60–100 | – | 45–110 | 45–110 | 1.1 GB VRAM |
| **4 cores**, defaults | **475** (455–490) | 585 (541–630) | 1136 (1075–1327) | **185** (175–190) | 187 | 2.35 GB |
| 4 cores, `TTS_N_TIMESTEPS=4 ASR_DECODER=ctc` | 395 | 454 | 854 | 101 | 104 | 2.24 GB |
| **2 cores**, defaults | **810** (781–930) | 1042 (996–1138) | 1727 (1681–2038) | **344** (303–376) | 331 | 2.19 GB |
| 1 core, defaults | 1437 | 1774 | 3073 | 422 | 439 | 2.29 GB |
| **2 hyperthreads of 1 core** (like a "2 vCPU" cloud box) | **1502** | 1708 | 2986 | 428 | 434 | 2.29 GB |

### Where the TTS time goes (2 cores, 48-char sentence, 3.46 s of audio)

| Stage | ms |
|---|---|
| espeak-ng phonemize | <1 |
| Matcha decoder (10 ODE steps) | 260–273 |
| **HiFi-GAN universal v1 vocoder** | **771–868** |
| Denoiser | 3 |

HiFi-GAN v1 dominates. ONNX Runtime 1.x on the same 2 threads ran the vocoder in **805 ms, against 828 ms in torch**, so exporting to ONNX is not worth doing. Cutting `tts_n_timesteps` from 10 to 4 saves only about 17 %. The CTC decoder is about 2× faster than RNNT but appended a stray `<unk>` to the transcript. The real CPU levers are:

1. **Shorter first chunks.** TTS time scales with audio length. Splitting the first LLM sentence at a comma or `।` makes the first chunk about 1 s of audio, so it synthesizes in about 0.3–0.5 s, while the following chunks are synthesized during playback. On 2 cores the real-time factor is about 0.3, so there are no gaps.
2. **A lighter vocoder.** HiFi-GAN v2 or v3, or Vocos, fine-tuned on this model's mels. This is a training task and is out of scope here.

### What this means on free hosts (estimates, not measured)

The numbers above come from a 5.4 GHz Zen 4 core with AVX-512. An Oracle A1 OCPU is one Ampere Altra (Neoverse N1, 3.0 GHz, 128-bit NEON) core. For conv-heavy fp32 inference, expect roughly **1.5–2.5× slower per core**. HF and other "2 vCPU" boxes are two hyperthreads of one core, like the bottom row.

| Host | TTS, first sentence (~40 chars) | ASR, 3 s | Turn latency (0.6 s endpointing + ASR + Groq first token ~0.3 s + TTS) |
|---|---|---|---|
| Home GPU (today) | 0.1 s | 0.1 s | about **1.1 s** |
| Oracle A1, **2 OCPU** (current Always Free) | 1.2–2.0 s | 0.5–0.9 s | about **2.6–3.8 s** (about 2–2.5 s with first-chunk splitting) |
| Oracle A1, 4 OCPU (only if PAYG keeps 4/24 free; unconfirmed) | 0.7–1.2 s | 0.3–0.5 s | about **1.9–2.6 s** |
| Any 2-vCPU host | 1.5–3.5 s | 0.45–1.0 s | 3–5 s (too slow) |
| Modal T4/L4 (warm) | about 0.1–0.2 s, plus about 0.2–0.3 s network RTT if the agent is far away | about 0.1 s + RTT | about **1.3–1.6 s** |

**Decision rule for Agent-6 and the user:** after provisioning, run `scripts/bench_models.py` on the VM. If the median TTS time for the 39-char sentence is **over 1.2 s**, or the ASR time for the 3 s clip is over 0.6 s, the CPU-only setup will feel sluggish. In that case, set up the Modal GPU hybrid (section 4.2).

## 3. Hosting comparison

| Option | CPU / RAM / GPU | Always on? | Cold start | Monthly cost | Card / KYC | Fits which process | Gotchas | Sources |
|---|---|---|---|---|---|---|---|---|
| **Oracle Cloud Always Free, Ampere A1 (arm64)** | **2 OCPU + 12 GB** in total (1,500 OCPU-h + 9,000 GB-h/month). It was 4/24 until it was cut quietly on **2026-06-15**. Plus 2× AMD E2.1.Micro (1/8 OCPU, 1 GB), 200 GB block storage, 10 TB egress. | Yes | None (always running) | **$0** | **Credit card** (no prepaid, virtual or PIN-debit cards) plus a mobile number. One account per person. | **All three** | "Out of host capacity" for A1 in busy regions. Always Free compute exists **only in the home region**, chosen once at signup. Idle reclaim if CPU p95, network **and** memory (A1) all stay under 20 % for 7 days; our ~3.5 GB of 12 GB resident (~29 %) keeps memory over the line. The 2026 cut was undocumented; support emails reportedly say PAYG accounts keep 4/24, but this is unconfirmed. Oracle Ubuntu images ship restrictive iptables rules, so ports 80/443 must be opened in both the VCN security list **and** iptables. | [OCI Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [InfoQ on the cut](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/), [OCI free FAQ](https://www.oracle.com/cloud/free/faq/) |
| **Modal** (serverless containers) | Any CPU, RAM or GPU size: T4 $0.000164/s (~$0.59/h), L4 $0.000222/s (~$0.80/h), CPU $0.0000131/physical-core/s, RAM $0.00000222/GiB/s | Only if you pay for `min_containers=1` (T4 24/7 ≈ $425/mo). Scales to zero by default. | Image pull + imports + model load: **estimated 20–40 s**. `scaledown_window` 2 s–20 min (default 60 s). Memory snapshots can shorten it. | **$30/month free credits** (Starter, $0 base, resets monthly). About 45 T4-hours including CPU and RAM. | Card not clearly required (third-party pages say no card; unverified). | **Model server (GPU)** | Python, but the image comes from our Dockerfile. Model files go in a Modal Volume. HTTPS `*.modal.run` URL. US/EU regions, so there is RTT from Asia. Cold start versus phone calls (section 5). | [Modal pricing](https://modal.com/pricing), [cold starts](https://modal.com/docs/guide/cold-start), [web endpoints](https://modal.com/docs/guide/webhooks) |
| **LiveKit Cloud agent hosting** (`lk agent create/deploy`) | CPU/RAM per instance not published. 1 GB build-context limit. | **No on Build.** "Deployed agents shut down after all active sessions end." | **10–20 s** before the agent joins the room. Paid plans keep agents warm. | **$0** on Build: 1 deployment, 1,000 agent-session minutes, 5 concurrent sessions. Ship is $50/mo. | No card for Build | **Agent only** (no GPU, no model server) | `load_fnc` and `load_threshold` cannot be customized on Cloud. Secrets arrive as env vars, or as files via `--secret-mount` at `/etc/secrets/<name>`. LIVEKIT_* values are auto-injected. The CLI offers to import `.env` files; don't use that (project rule). | [Pricing](https://livekit.com/pricing), [quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/), [managing deployments](https://docs.livekit.io/deploy/agents/managing-deployments.md), [secrets](https://docs.livekit.io/deploy/agents/secrets.md) |
| LiveKit Cloud itself (media, SIP) | – | Yes | – | Build: 5,000 WebRTC participant-min, 1 free US number with **50 inbound min**, 1,000 third-party SIP min, 100 concurrent connections | No card | Rooms and telephony (already in use) | Self-hosted agents count against **WebRTC participant minutes**, not agent-session minutes. | [Pricing](https://livekit.com/pricing), and see `docs/research/telephony.md` |
| **Hugging Face Spaces, CPU Basic** | 2 vCPU / 16 GB / 50 GB disk | Sleeps after **48 h** without a visitor; a visit wakes it | Rebuild or restart, then about 30–60 s of model load | Hardware is free, **but** creating a Gradio or Docker Space on compute now **requires a paid plan** (PRO $9/mo). Only static Spaces are free. | Card for PRO | (Model server) | Since about July 2026, free accounts cannot host Docker on cpu-basic. 2 vCPU are hyperthreads, so latency is 3–5 s per turn (see table). HTTP requests to `*.hf.space` do wake it, but a phone call arriving after 48 h idle waits for the boot. | [HF hardware](https://huggingface.co/docs/hub/spaces-gpus), [HF pricing](https://huggingface.co/pricing), [community thread](https://discuss.huggingface.co/t/official-community-complaint-revert-free-cpu-basic-spaces-and-remove-anti-developer-sdk-restrictions/177703) |
| HF Spaces, CPU Upgrade (PRO) | 8 vCPU / 32 GB | Yes (paid hardware never sleeps) | – | $0.03/h ≈ **$22/mo + $9 PRO** | Card | Model server | Not free. About the same money as a small VPS. | [HF hardware](https://huggingface.co/docs/hub/spaces-gpus) |
| **HF ZeroGPU** | Half an RTX Pro 6000 per `@spaces.GPU` call | Per call, queued | Queue plus GPU attach on every call | Free hosting for 2 Spaces (account older than 30 days). Free users get **5 min of GPU per day**. | – | **Not usable** | **Gradio SDK only.** Supported Python is **3.10 / 3.12** (we need 3.11 for NeMo 1.23). Quota is per *caller* account. GPU attach per request adds latency. | [ZeroGPU docs](https://huggingface.co/docs/hub/spaces-zerogpu) |
| Google Cloud Always Free | 1× e2-micro (2 shared vCPU at 25 %, 1 GB) in us-west1/us-central1/us-east1, 30 GB disk, **1 GB egress/mo** | Yes | – | $0 (plus a 90-day $300 trial) | Billing account + card | Web or agent at most | 1 GB of RAM cannot hold the model server. 1 GB of egress is used up quickly by agent audio. Cloud Run's free tier (180k vCPU-s, 360k GiB-s) is about 50 vCPU-hours, which is not 24/7. | [GCP free tier](https://docs.cloud.google.com/free/docs/free-cloud-features) |
| Render (free web service) | 512 MB, under 1 CPU, 750 h/mo | Spins down after **15 min** idle | **About 1 min** to wake | $0 | No card | **Web** only (token endpoint) | Too small for the agent's VAD and job processes. A 1-minute wake breaks "open page, click call" unless it is pre-pinged. | [flaviocopes free-tier survey, 2026-09](https://flaviocopes.com/hosting-free-tiers/) |
| Koyeb (free instance) | 0.1 vCPU / 512 MB / 2 GB SSD, one per organization, Frankfurt or Washington | Scales to zero after about 1 h idle | Seconds | $0 | Reports say card + $29 pre-auth hold since Feb 2026 (unverified). Acquired by Mistral, Feb 2026. | Web only | Far too small for anything else | [Koyeb instances](https://www.koyeb.com/docs/reference/instances), [scale-to-zero](https://www.koyeb.com/docs/run-and-scale/scale-to-zero) |
| Railway | Free plan: 0.5 GB / 1 vCPU, funded by a $1/mo credit, after a $5 trial | – | – | about $0–1 | GitHub verification | Web only | The $1 credit does not cover 24/7 even for a tiny service | [flaviocopes](https://flaviocopes.com/hosting-free-tiers/) |
| Fly.io | No free allowance; 7-day trial with 2 machine-hours | – | – | Pay-as-you-go | Card | – | Not free | [flaviocopes](https://flaviocopes.com/hosting-free-tiers/) |
| Lightning AI | One free CPU Studio. Free credits reportedly became a one-time grant of up to 30 (Sept 2026). | Studio restarts every 4 h (reported) | – | Free credits run out | Card for the larger grant | – | Not a 24/7 server; pricing is in flux and unverified | [Lightning billing FAQ](https://lightning.ai/docs/platform/overview/faq/billing.md), [UsagePricing](https://www.usagepricing.com/blueprint/activity/lightning-ai-2026-10-22-free-storage-cap-200gb) |
| Kaggle / Colab | GPU notebooks | **No**: 12 h sessions, about 30 GPU-h/week (Kaggle), idle disconnects (Colab) | – | $0 | – | Testing only | Not 24/7 and against their terms for serving | [Colab FAQ](https://research.google.com/colaboratory/faq.html), [Colab idle shutdown](https://docs.cloud.google.com/colab/docs/idle-shutdown) |
| **Cloudflare Tunnel** (if the user keeps a cheap home device such as an old laptop, mini-PC or Raspberry Pi 5 8 GB) | – | As reliable as the device | – | Free | Named tunnels need a free Cloudflare account and **a domain on Cloudflare DNS**. Quick tunnels need neither, but give a random `trycloudflare.com` URL, no uptime SLA, a 200 in-flight request cap and no SSE. | Exposes **web** (and the model server, if it runs at home) | The agent never needs a tunnel, because it dials out to LiveKit. A tunnel only matters for the browser page and for a remote model server. A home Pi 5 on CPU is in the same speed class as Oracle A1. | [Quick tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), [tunnel guide](https://flaviocopes.com/cloudflare-tunnel/) |

### arm64 (Oracle A1) compatibility check

| Dependency | arm64 status |
|---|---|
| torch / torchaudio 2.11.0 | `+cpu` **`manylinux_2_28_aarch64` cp311 wheels exist** on `https://download.pytorch.org/whl/cpu`, checked with curl today. The `cu128` aarch64 wheel also exists, but it drags in about 4 GB of `nvidia-*` wheels. Use the CPU index. |
| Matcha-TTS Cython extension (`vendor/Matcha-TTS/setup.py` uses `cythonize`) | Builds from source. Needs `build-essential` (already in the Dockerfile). |
| `texterrors` 1.1.9 (NeMo ASR dependency) | **No linux-aarch64 wheel** in `uv.lock` (x86_64, i686, mac and win only), so it builds from the sdist with a C++ compiler (`build-essential` is enough). |
| `antlr4-python3-runtime`, `distance`, `kaldi-python-io`, `sox`, `docopt`, `wget` | sdist-only, but pure Python. Fine. |
| editdistance, numpy<2, scipy, soundfile, numba, sentencepiece | aarch64 wheels in the lock |
| espeak-ng | Debian and Ubuntu arm64 packages exist. **Version caveat:** the dev box has espeak-ng **1.52.0** (Fedora). Ubuntu 24.04 and Debian bookworm ship 1.51; Debian trixie ships 1.52 (check with `espeak-ng --version` in the image). Phoneme output can differ between versions, and the TTS is sensitive to that (see CLAUDE.md). Run the TTS→ASR CER check inside the image. |

## 4. Recommended architecture

### 4.1 Primary: everything on one Oracle A1 VM ($0)

```
 Phone (PSTN) ──► LiveKit US number / SIP ─┐                       LiveKit Cloud (Build plan, free)
 Browser (HTTPS page + WebRTC) ────────────┼────────────────────►  rooms · SIP · media edge
                                           │                              ▲
                                           │ GET https://<name>.duckdns.org│ outbound WSS (no inbound port)
                                           ▼                              │
 ┌──────────────── Oracle Cloud A1.Flex · 2 OCPU · 12 GB · Ubuntu 24.04 arm64 · home region ─────────────┐
 │  docker compose -f docker/compose.oracle.yml                                                          │
 │                                                                                                       │
 │  caddy :80/:443  ──reverse_proxy──►  web :8080   (static page + POST /api/token, access_code set)     │
 │  (Let's Encrypt)                                                                                      │
 │                                     agent        (python -m agent start; LIVEKIT_* + GROQ from yml)   │
 │                                       │  http://models:9000  (compose network only, X-API-Key)        │
 │                                       ▼                                                               │
 │                                     models :9000 (DEVICE=cpu, OMP_NUM_THREADS=2, never published)     │
 │                                                                                                       │
 │  /srv/nepali_voice/application.yml (chmod 600, mounted read-only in all three)                        │
 │  /srv/nepali_voice/asr, /tts (model files, read-only)                                                 │
 └───────────────────────────────────────────────────────────────────────────────────────────────────────┘
                                         │ HTTPS (outbound)
                                         ▼
                                 Groq API (LLM)
```

- **Network.** Only 80 and 443 are open, for Caddy, the browser page and certificate issuance. The agent dials out to LiveKit, so it needs no inbound port. The model server stays on the compose network. Keep `models_api_key` set anyway as defense in depth; it costs nothing.
- **TLS.** Browsers allow microphone access only over HTTPS. Caddy gets a Let's Encrypt certificate automatically for a free hostname: DuckDNS (`<name>.duckdns.org`, a stable name with a token-based updater) or `<ip-with-dashes>.sslip.io`, which needs no signup. With a domain on Cloudflare, a named Cloudflare Tunnel avoids opening any ports. For zero setup during testing, use the LiveKit Agents Playground instead of our web page.
- **Secrets.** Copy one `application.yml` to the VM over scp, `chmod 600` it, and mount it read-only at `/srv/application.yml` in each container, as the existing compose file does. Container-specific values (`DEVICE=cpu`, `MODELS_URL=http://models:9000`, model paths, `WEB_HOST=0.0.0.0`) go in compose `environment:`, which overrides the YAML under the existing precedence rules. No `.env` files.
- **Region.** Pick the Oracle home region closest to the callers that has A1 capacity, for example `ap-mumbai-1`, `ap-hyderabad-1` or `ap-singapore-1` for Nepal. LiveKit Cloud routes media through its nearest edge, so the agent should sit near that edge. Groq is in the US either way, and the LLM call is a single streamed request.
- **CPU contention.** On 2 OCPU, ASR and TTS each take a model lock and use torch threads. Set `OMP_NUM_THREADS=2` and `MKL_NUM_THREADS=2` for `models`. Give the agent `cpus: 0.5` or none. The LiveKit worker computes its load from **its own cgroup** inside a container (`CGroupV2CPUMonitor`). Run it in a container so that model inference spikes don't push the worker over its 0.7 production `load_threshold`, which would make it refuse new calls. Run natively on the same host, it would see whole-machine CPU.
- **Concurrency.** One call at a time is comfortable. A second simultaneous call doubles the latency, because the model locks serialize requests. That is fine for personal use.
- **Cold starts.** None in normal operation. After a reboot or deploy, the model server needs about 30–60 s on A1, and the agent's `depends_on: service_healthy` holds the worker back until then.
- **Keeping the VM.** Oracle reclaims an idle instance only when CPU, network and memory are *all* under 20 % for 7 days. The model server's resident ~2.3 GB plus the agent keeps memory at about 25–30 % of 12 GB, so the VM is not idle. Don't add swap-heavy tricks or resize the VM to 24 GB without checking this again.

### 4.2 Upgrade / fallback: GPU model server on Modal, agent and web elsewhere

Use this when the Oracle benchmark misses the decision rule, or Oracle refuses the card.

```
 Phone/Browser ─► LiveKit Cloud ◄──WSS── agent ──HTTPS + X-API-Key──► Modal: models (T4/L4, scale-to-zero,
                                          │                             scaledown_window=300 s, Volume
                                          │                             with asr/ + tts/)
          where the agent runs:  (a) Oracle A1 VM (as above, minus the models service), or
                                 (b) LiveKit Cloud agent hosting (free Build: 10–20 s cold start)
          where web runs:        (a) Oracle VM + Caddy, or (b) Render free (pings Modal + itself on page load)
```

- **Cost.** A T4 container (1 core + 4 GiB) costs about $0.67/h. The $30 credit therefore covers about **45 warm hours a month**. Each call bills its length plus `scaledown_window`; at 300 s, that is roughly 250–300 ten-minute calls a month. Billing stops when the container scales to zero.
- **Cold start against a phone call.** The budget: Modal boot + imports + model load is estimated at 20–40 s (to be measured; GPU warm-up is fast). Mitigations, in order:
  1. **Wake early.** At the start of `entrypoint`, before `session.start`, fire a background `GET {models_url}/v1/health`. The web page's `/api/token` handler should do the same when the page *loads*, before the user clicks Call.
  2. **Pre-recorded greeting.** Play a pre-rendered greeting WAV (generated once with our TTS and shipped in `agent/assets/`) with `session.say(..., audio=...)` while the models load. Retry STT and TTS on 503 `model_not_ready`; the plugins already rely on `conn_options` retries.
  3. **`scaledown_window` of 300–600 s,** so that consecutive turns and back-to-back calls stay warm.
  4. Optionally, **memory snapshots** (`enable_memory_snapshot=True`) for the import-heavy part. This is not verified for NeMo.
- **Fallback for the agent: LiveKit Cloud hosting.** No server is needed, but on Build a cold agent takes 10–20 s to join the room, *in parallel* with the Modal cold start. The phone caller hears silence for that long after a quiet period. This is fine for a browser demo (the page can show "connecting…") and bad for phone calls. Secrets: `lk agent create --secret-mount application.yml --secrets APP_CONFIG=/etc/secrets/application.yml`. LiveKit injects `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` as env vars, which override the YAML anyway.
- **Network.** The `*.modal.run` endpoints are in US/EU regions. An agent in Mumbai pays about 2 × 200–250 ms RTT per turn (one ASR and one TTS request). With the Modal hybrid, either put the Oracle VM in a US region, accepting longer LiveKit-edge-to-agent hops for Nepali callers, or accept the RTT. Measure both.

### Latency budget summary (from the end of the caller's speech to the first agent audio)

| Stage | Home GPU | Oracle 2 OCPU (est.) | Oracle + Modal warm | Modal cold |
|---|---|---|---|---|
| VAD endpointing (`min_endpointing_delay`) | 0.6 s | 0.6 s | 0.6 s | 0.6 s |
| ASR | 0.1 s | 0.5–0.9 s | 0.1 s + RTT | +20–40 s (first turn only) |
| Groq first token + first sentence | 0.2–0.4 s | 0.2–0.4 s | 0.2–0.4 s | same |
| TTS of the first chunk | 0.1 s | 0.5–2.0 s (with or without first-chunk splitting) | 0.1 s + RTT | – |
| **Total** | **≈1.1 s** | **≈2–3.8 s** | **≈1.3–1.8 s** | first turn 20–40 s unless pre-woken |

## Implementation tasks for Agent-6

Work in this order. T1–T6 give the $0 primary setup; T7–T9 add the GPU upgrade.

**T1. Let torch come from the CPU or the CUDA index (`pyproject.toml`, `uv.lock`).** This is the blocker today: `[tool.uv.sources] torch = { index = "pytorch-cu128" }` forces CUDA wheels on every platform. Use uv's documented extras-with-conflicts pattern ([uv PyTorch guide](https://docs.astral.sh/uv/guides/integration/pytorch/)):
```toml
[project.optional-dependencies]
models = [ ...everything except torch/torchaudio/torchvision... ]
cpu   = ["torch>=2.7", "torchaudio>=2.7", "torchvision>=0.22"]
cu128 = ["torch>=2.7", "torchaudio>=2.7", "torchvision>=0.22"]

[tool.uv]
conflicts = [[{ extra = "cpu" }, { extra = "cu128" }]]

[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true

[tool.uv.sources]
torch       = [{ index = "pytorch-cpu", extra = "cpu" }, { index = "pytorch-cu128", extra = "cu128" }]
torchaudio  = [{ index = "pytorch-cpu", extra = "cpu" }, { index = "pytorch-cu128", extra = "cu128" }]
torchvision = [{ index = "pytorch-cpu", extra = "cpu" }, { index = "pytorch-cu128", extra = "cu128" }]
```
Then run `uv lock`. Check that the lock holds `+cpu` aarch64 and x86_64 wheels. Leave the existing constraints and overrides untouched. `uv sync --all-extras` would now fail because of the conflict, so update the commands everywhere: GPU dev is `uv sync --extra models --extra cu128 --extra agent --extra web --group dev`, CPU is `--extra models --extra cpu`. Update CLAUDE.md "Commands", README step 7, `docker/Dockerfile.models` (`--extra models --extra cu128`) and any CI. Also check whether NeMo or Lightning pull torch in transitively without the extra; the conflict markers must cover that case.

**T2. `docker/Dockerfile.models-cpu` (multi-arch: amd64 and arm64).**
- Base `docker.io/library/python:3.11-slim-trixie`, for espeak-ng 1.52 like the dev box. Verify with `espeak-ng --version` in the build log. The alternative is `ubuntu:24.04` with uv-managed Python, but that gives espeak 1.51.
- `apt-get install espeak-ng libsndfile1 build-essential git curl ca-certificates` (`build-essential` is needed for Matcha's Cython and texterrors on arm64). `sox` and `ffmpeg` are probably not needed for inference; check NeMo's imports.
- `COPY pyproject.toml uv.lock README.md vendor ./` → `uv sync --frozen --no-dev --extra models --extra cpu --no-install-project` → copy `common/` and `app/`.
- `ENV DEVICE=cpu LOAD_MODELS=true OMP_NUM_THREADS=2 PYTHONUNBUFFERED=1`.
- `HEALTHCHECK --interval=30s --timeout=5s --start-period=240s CMD curl -fsS http://localhost:9000/v1/health`. ARM loading is slower, so keep the start period long.
- The model files stay mounted, not baked into the image, as today.
- Build on the VM itself, which is native arm64 (QEMU cross-builds of NeMo are very slow). Optionally add a `docker buildx --platform linux/arm64,linux/amd64` command to the docs.

**T3. `docker/compose.oracle.yml`** (keep the existing GPU `docker-compose.yml` as it is):
- `models`: `Dockerfile.models-cpu`, env for `ASR_MODEL_PATH`, `TTS_CKPT_PATH` and `TTS_VOCODER_PATH` under `/models/...`, volumes for `../application.yml:/srv/application.yml:ro` and `../asr`, `../tts` read-only, `expose: ["9000"]` only, `restart: unless-stopped`, `mem_limit: 4g`.
- `agent`: existing `Dockerfile.agent` (check that `uv sync --extra agent` with `livekit-agents[silero]` resolves on arm64; onnxruntime has aarch64 wheels), `MODELS_URL=http://models:9000`, `depends_on: models: condition: service_healthy`, `restart: unless-stopped`.
- `web`: a new small `docker/Dockerfile.web` (the `web` extra only, like `Dockerfile.agent`), `WEB_HOST=0.0.0.0`, `expose: ["8080"]`, `restart: unless-stopped`.
- `caddy`: `caddy:2` image, `ports: ["80:80", "443:443"]`, volumes for `./Caddyfile:/etc/caddy/Caddyfile:ro`, `caddy_data:/data`, `caddy_config:/config`. `docker/Caddyfile`: `{$WEB_DOMAIN} { reverse_proxy web:8080 }`. Put `WEB_DOMAIN` in the compose `environment:` block, read from the shell environment. Alternatively, add a `web.public_domain` key to `application.yml` and have the deploy script render the Caddyfile from it. In that case, add the key to both `WebSettings` and `application.example.yml` (`test_example_file_keys_all_map_to_settings` enforces this).
- **Require `web.access_code` in this deployment.** The page is public, and every call uses Groq, LiveKit and CPU quota.

**T4. Host provisioning script, `scripts/provision_oracle.sh`.** It runs once on a fresh Ubuntu 24.04 arm64 VM and must be idempotent:
- Install Docker Engine and the compose plugin, `git` and `ufw` (or edit iptables directly).
- **Open 80 and 443 in iptables.** The Oracle Ubuntu image has a REJECT rule in `INPUT`, so insert ACCEPT rules before it and save them with `netfilter-persistent save`. Print a reminder to add the matching ingress rules to the VCN security list in the console.
- Add 2–4 GB of swap as a safety net during the first `uv sync` and Cython build.
- Enable unattended-upgrades.
- Create `/srv/nepali_voice`, owned by a `deploy` user.

**T5. Deploy script, `scripts/deploy_oracle.sh <user@host>`,** run from the dev box:
- `rsync` the repo, excluding `.venv`, `.git` and `__pycache__`, plus `vendor/` (needed for the image build, never committed) and `asr/` and `tts/`. Model files are sent only when their checksums change.
- `scp application.yml`, then `chmod 600` it on the host.
- `ssh` and run `docker compose -f docker/compose.oracle.yml up -d --build`, then poll `docker compose ps` until `models` is healthy.
- Run `scripts/smoke_tts.sh` *inside* the agent container. Alternatively, `curl` the health endpoint through `docker compose exec models` with the API key read from the YAML.

`docker compose ... restart: unless-stopped` plus Docker's systemd unit handles reboots. A systemd unit is only needed for native, non-Docker installs; in that case, provide `deploy/systemd/nepali-models.service`, `nepali-agent.service` and `nepali-web.service` with `Restart=always`, `EnvironmentFile=` **not used** (project rule), `WorkingDirectory=/srv/nepali_voice`, and `Environment=DEVICE=cpu`.

**T6. `scripts/bench_models.py`.** Turn the benchmark used here (TTS of 3 fixed Nepali sentences, ASR of a 3 s clip at 16 and 48 kHz, median/min/max, 6 runs) into a committed script. It should read `MODELS_URL` and `MODELS_API_KEY` the same way `smoke_tts.sh` does. Document the decision rule from section 2 in the README's "Deployment" section.

**T7 (CPU latency, optional but cheap). First-chunk splitting.** Make the first synthesized chunk of each reply short by splitting it at `,` `।` `?`. Check how LiveKit 1.8 tokenizes text for a non-streaming TTS (`tts.StreamAdapter` and its `sentence_tokenizer`) before choosing between a custom tokenizer passed in and `NepaliTTS`. Note that `NepaliTTS` must still emit audio for every chunk (CLAUDE.md).

**T8 (GPU upgrade). `deploy/modal_app.py`.**
- Build the image with `modal.Image.from_dockerfile("docker/Dockerfile.models", context_dir=".")`, or a CUDA base with `uv sync --extra models --extra cu128`.
- Put the model files in a `modal.Volume` named `nepali-models` (`modal volume put`), mounted at `/models`.
- `@app.function(gpu="T4", scaledown_window=300, timeout=600, secrets=[modal.Secret.from_name("nepali-voice")])`, with `@modal.concurrent(max_inputs=8)` and `@modal.asgi_app()` returning `app.main:app`.
- The Modal secret holds env vars only: `MODELS_API_KEY`, `DEVICE=cuda` and the `*_PATH` values. This matches the "env vars override application.yml" rule; no `.env` file is involved.
- On the agent side, the only config change is `agent.models_url: https://<workspace>--nepali-models-....modal.run` plus the same `shared.models_api_key`.
- Document `modal deploy deploy/modal_app.py` in the README, and measure the cold start.

**T9 (GPU upgrade). Cold-start handling in the agent and web.**
- In `agent/worker.py::entrypoint`, start a background `GET /v1/health` request to wake the model server before `session.start`.
- Add an optional pre-rendered greeting clip: new settings `agent.greeting_audio_path`, added to `AgentSettings` and `application.example.yml`.
- In `web/main.py`, fire a wake ping to `MODELS_URL` from the page-load or token route. That needs the web process to know `models_url` and `models_api_key`, so add them to the web settings' YAML sections (`agent`, `shared`) or to new `web.*` keys, and update the example file and the test.
- Increase `agent.stt_timeout_s` and `agent.tts_timeout_s` only if testing shows the retries can't cover the cold start. Prefer the wake ping.

**T10. Docs.** Add a "Deploying without your PC" README section: Oracle steps (signup, region, A1 shape 2 OCPU / 12 GB, Ubuntu 24.04 arm64, security list), `provision_oracle.sh`, `deploy_oracle.sh`, DuckDNS or sslip.io plus Caddy, and the LiveKit dispatch rule (unchanged). Update CLAUDE.md "Commands" (new uv extras) and "Things that are easy to break": the cpu/cu128 extras conflict, the Oracle iptables rule, and the espeak-ng version.

**Verification for Agent-6.**
- `uv run pytest`, and `uv run pytest -m gpu` on the dev box, still pass after T1.
- In the CPU image, run the TTS→ASR round trip with `DEVICE=cpu`. The `gpu`-marked test may need a `DEVICE`-aware variant, for example a `cpu_models` marker. Mean CER must stay under 15 % with that image's espeak-ng.
- `docker compose -f docker/compose.oracle.yml config` must validate. Ideally, run the CPU image locally under `--platform linux/arm64` once to catch build breaks before touching the VM.

## Risks

1. **Oracle capacity and policy churn.** A1 is often unavailable ("out of host capacity") in busy home regions, and the home region can't be changed after signup. Oracle halved the free A1 allowance without notice in June 2026 and could cut it again. Instances over the limits get disabled.
2. **Card rejection.** Oracle refuses prepaid, virtual and PIN-debit cards, which matters for Nepali-issued cards. Without Oracle, the free path is LiveKit Cloud agent hosting plus Modal, with cold starts on both.
3. **CPU latency.** The arm64 numbers are estimates. If they come in at the slow end (about 3–4 s per turn), the experience is poor without the GPU hybrid or a lighter vocoder.
4. **espeak-ng version drift** in the new images can silently degrade TTS (CLAUDE.md). Mitigated by the CER check in the image.
5. **Modal free credits are a monthly budget, not a guarantee.** A runaway `min_containers` setting or a long `scaledown_window` burns them. Set a workspace budget alert. Modal's terms or credits may change, as HF's did in 2026.
6. **Public web page means public cost exposure.** Groq free-tier rate limits, LiveKit Build caps (50 inbound phone minutes, 5,000 WebRTC participant minutes) and CPU all get used by anyone who finds the URL. `web.access_code` and `agent.max_call_duration_s` are the controls.
7. **Single VM, single point of failure.** There is no high availability. Docker restart policies cover crashes, not host loss. Keep `deploy_oracle.sh` reproducible so the VM can be rebuilt in minutes, and back up `application.yml` off-box.

## Open questions for the user

1. **Will you add a credit or debit card (not prepaid or virtual) for Oracle identity verification?** It is not charged for Always Free resources. If yes, should we also upgrade to PAYG? That reportedly keeps 4 OCPU / 24 GB free (unconfirmed, and PAYG removes the "free only" safety net, so set a budget alert).
2. **Which Oracle home region?** Closest to Nepal is Mumbai, Hyderabad or Singapore. A US region is better if we expect to add the Modal GPU later.
3. **Is about 2–3 s of response lag acceptable** for the free CPU setup, or should we plan on Modal's $30/month credits for GPU speed, with the cold-start mitigations?
4. **Do you own a domain** (it enables a Cloudflare named tunnel or a nicer URL), or is `something.duckdns.org` or sslip.io fine?
5. **Who will call it?** Only you (then the Playground or an access-coded page is enough), or other people (then the access code, rate limits and the 50-minute LiveKit phone cap matter)? See `docs/research/telephony.md` for the phone-number side.
6. **Is there a spare always-on device at home** (old laptop, mini-PC with an NVIDIA GPU)? An old GPU box plus a Cloudflare Tunnel or Tailscale would beat every free CPU option on latency. The user said "without my PC", but a different, low-power box may be acceptable.

## Sources

- Oracle Always Free resources (2 OCPU / 12 GB A1, idle reclaim, home region, out of host capacity): https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm
- InfoQ, "Oracle quietly halves Free Tier Ampere A1 limits" (2026-07): https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/
- Oracle free tier FAQ (card types, one account per person): https://www.oracle.com/cloud/free/faq/
- LiveKit pricing (Build plan: 1 deployment, 1,000 agent-session minutes, no cold-start prevention, 50 US inbound minutes): https://livekit.com/pricing
- LiveKit quotas and limits (Build cold start, 1 GB build context): https://docs.livekit.io/deploy/admin/quotas-and-limits/
- LiveKit managing deployments (scale to zero on Build, 10–20 s): https://docs.livekit.io/deploy/agents/managing-deployments.md
- LiveKit agent secrets (`--secret-mount`, injected LIVEKIT_*): https://docs.livekit.io/deploy/agents/secrets.md
- Hugging Face Spaces hardware (CPU Basic 2 vCPU / 16 GB, paid plan needed for compute Spaces, 48 h sleep): https://huggingface.co/docs/hub/spaces-gpus
- Hugging Face pricing (PRO $9/mo, CPU Upgrade $22/mo): https://huggingface.co/pricing
- HF community thread on the 2026 free CPU change: https://discuss.huggingface.co/t/official-community-complaint-revert-free-cpu-basic-spaces-and-remove-anti-developer-sdk-restrictions/177703
- HF ZeroGPU (Gradio only, Python 3.10/3.12, quotas): https://huggingface.co/docs/hub/spaces-zerogpu
- Modal pricing ($30/mo Starter credits, per-second rates): https://modal.com/pricing
- Modal cold starts (`scaledown_window`, `min_containers`): https://modal.com/docs/guide/cold-start
- Modal web endpoints (`@modal.asgi_app`, `*.modal.run`, auth): https://modal.com/docs/guide/webhooks
- Google Cloud free tier (e2-micro, Cloud Run, card required): https://docs.cloud.google.com/free/docs/free-cloud-features
- Free-tier survey, checked 2026-09-16 (Render, Railway, Fly.io, Cloud Run): https://flaviocopes.com/hosting-free-tiers/
- Koyeb instances and scale-to-zero: https://www.koyeb.com/docs/reference/instances, https://www.koyeb.com/docs/run-and-scale/scale-to-zero
- Lightning AI billing FAQ and pricing change report: https://lightning.ai/docs/platform/overview/faq/billing.md, https://www.usagepricing.com/blueprint/activity/lightning-ai-2026-10-22-free-storage-cap-200gb
- Colab FAQ and idle shutdown: https://research.google.com/colaboratory/faq.html, https://docs.cloud.google.com/colab/docs/idle-shutdown
- Cloudflare quick tunnels: https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/ ; named tunnel guide: https://flaviocopes.com/cloudflare-tunnel/
- uv + PyTorch (CPU/CUDA extras with `conflicts`): https://docs.astral.sh/uv/guides/integration/pytorch/
- PyTorch CPU wheel index (aarch64 cp311 torch/torchaudio 2.11.0+cpu present): https://download.pytorch.org/whl/cpu/torch/
- Local code facts: `livekit/agents/worker.py` (load threshold 0.7 in production, `num_idle_processes = cpu_count`, cgroup-aware CPU monitor in `utils/hw/cpu.py`), `uv.lock` (texterrors has no aarch64 wheel), `vendor/Matcha-TTS/setup.py` (Cython).
