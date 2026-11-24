/* आवाज browser client: token -> LiveKit room -> mic -> agent audio, live transcript, orb. */
(() => {
  "use strict";

  const LK = window.LivekitClient;
  const AGENT_JOIN_TIMEOUT_MS = 15000;
  const TOPIC_TRANSCRIPTION = "lk.transcription";
  const ATTR_AGENT_STATE = "lk.agent.state";
  const ATTR_SEGMENT_ID = "lk.segment_id";
  const ATTR_FINAL = "lk.transcription_final";

  // [Nepali, English] for every state the page can show.
  const STATES = {
    idle: ["तयार", "Ready"],
    connecting: ["जोड्दै…", "Connecting"],
    waiting: ["सहायक पर्खँदै…", "Waiting for the agent"],
    initializing: ["सुरु हुँदै…", "Starting up"],
    listening: ["सुन्दैछु…", "Listening"],
    thinking: ["सोच्दैछु…", "Thinking"],
    speaking: ["बोल्दैछु…", "Speaking"],
    reconnecting: ["फेरि जोड्दै…", "Reconnecting"],
    ended: ["कल सकियो", "Call ended"],
    error: ["समस्या भयो", "Something went wrong"],
  };
  const CONN_LABELS = {
    offline: "Offline",
    connecting: "Connecting",
    connected: "Live",
    reconnecting: "Reconnecting",
  };

  const $ = (id) => document.getElementById(id);
  const ui = {
    body: document.body,
    statusNe: $("status-ne"),
    statusEn: $("status-en"),
    connLabel: $("conn-label"),
    callBtn: $("call-btn"),
    endBtn: $("end-btn"),
    muteBtn: $("mute-btn"),
    muteNe: $("mute-ne"),
    muteEn: $("mute-en"),
    unlockBtn: $("audio-unlock"),
    alert: $("alert"),
    alertNe: $("alert-ne"),
    alertEn: $("alert-en"),
    accessForm: $("access-form"),
    accessInput: $("access-code"),
    voiceInputs: document.querySelectorAll('input[name="voice"]'),
    timer: $("timer"),
    log: $("log"),
    logEmpty: $("log-empty"),
    srLog: $("sr-log"),
  };

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /** An error with a message in both languages. */
  class CallError extends Error {
    constructor(ne, en, { info = false } = {}) {
      super(en);
      this.ne = ne;
      this.en = en;
      this.info = info;
    }
  }

  // ---------------------------------------------------------------- orb (centrepiece)

  /**
   * The flag's 12-rayed sun inside a ring of 108 mala beads, drawn on a canvas.
   * Listening: cool moonlight, beads follow the caller's voice. Thinking: a marigold bead
   * travels round the mala. Speaking: the sun turns crimson and the beads follow the agent.
   */
  class Orb {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.mode = "idle";
      this.sources = { agent: null, mic: null };
      this.beads = 108;
      this.bands = 54; // mirrored onto the 108 beads
      this.spectrum = new Float32Array(this.bands);
      this.level = 0;
      this.mix = 0; // 0 = moon (snow/blue), 1 = sun (crimson/gold)
      this.rotation = 0;
      this.chase = 0;
      this.freq = null;
      this.wave = null;
      this.last = performance.now();
      this.resize = this.resize.bind(this);
      this.frame = this.frame.bind(this);
      new ResizeObserver(this.resize).observe(canvas);
      this.resize();
      requestAnimationFrame(this.frame);
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const { width, height } = this.canvas.getBoundingClientRect();
      this.canvas.width = Math.max(1, Math.round(width * dpr));
      this.canvas.height = Math.max(1, Math.round(height * dpr));
    }

    setMode(mode) {
      this.mode = mode;
    }

    setSource(kind, analyser) {
      this.sources[kind] = analyser;
    }

    /** Which audio drives the beads: the agent while it speaks, the caller otherwise. */
    activeAnalyser() {
      if (this.mode === "speaking") return this.sources.agent;
      if (this.mode === "listening" || this.mode === "thinking") return this.sources.mic;
      return null;
    }

    sample() {
      const analyser = this.activeAnalyser();
      let level = 0;
      if (analyser) {
        if (!this.freq || this.freq.length !== analyser.frequencyBinCount) {
          this.freq = new Uint8Array(analyser.frequencyBinCount);
          this.wave = new Float32Array(analyser.fftSize);
        }
        analyser.getByteFrequencyData(this.freq);
        analyser.getFloatTimeDomainData(this.wave);
        let sum = 0;
        for (let i = 0; i < this.wave.length; i++) sum += this.wave[i] * this.wave[i];
        level = Math.min(1, Math.sqrt(sum / this.wave.length) * 5);
      }
      for (let b = 0; b < this.bands; b++) {
        // speech lives in the low bins: bin 1..54 covers ~90 Hz..5 kHz at fftSize 512
        const raw = analyser ? this.freq[b + 1] / 255 : 0;
        const v = Math.max(0, Math.min(1, (raw - 0.3) / 0.55));
        this.spectrum[b] = Math.max(v, this.spectrum[b] * 0.9);
      }
      this.level += (level - this.level) * (level > this.level ? 0.35 : 0.12);
    }

    frame(now) {
      const dt = Math.min(0.1, (now - this.last) / 1000);
      this.last = now;
      this.sample();

      const still = reducedMotion.matches;
      const targetMix = { speaking: 1, thinking: 0.55, connecting: 0.2, waiting: 0.2 }[this.mode] ?? 0;
      this.mix += (targetMix - this.mix) * Math.min(1, dt * 4);
      const spin = { thinking: 0.9, speaking: 0.18, listening: 0.06 }[this.mode] ?? 0.03;
      if (!still) this.rotation += spin * dt;
      this.chase += dt * 34; // beads per second

      this.draw(now / 1000, still);
      requestAnimationFrame(this.frame);
    }

    draw(t, still) {
      const { ctx, canvas } = this;
      const w = canvas.width;
      const h = canvas.height;
      const s = Math.min(w, h);
      const cx = w / 2;
      const cy = h / 2;
      const amp = still ? 0.35 : 1;
      const lvl = this.level * amp;
      const mix = this.mix;
      ctx.clearRect(0, 0, w, h);

      // Glow: flag-blue at rest, crimson when the agent talks.
      const breath = still ? 0 : Math.sin(t * 1.6) * 0.04;
      const glowR = s * (0.42 + lvl * 0.08 + breath * 0.5);
      const glow = ctx.createRadialGradient(cx, cy, s * 0.05, cx, cy, glowR);
      glow.addColorStop(0, rgba(lerpColor([0, 56, 147], [220, 20, 60], mix), 0.55 + lvl * 0.35));
      glow.addColorStop(1, "rgba(5,13,43,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, glowR, 0, Math.PI * 2);
      ctx.fill();

      // Mala ring.
      const ringR = s * 0.4;
      ctx.strokeStyle = "rgba(244,241,234,0.12)";
      ctx.lineWidth = Math.max(1, s * 0.002);
      ctx.beginPath();
      ctx.arc(cx, cy, ringR, 0, Math.PI * 2);
      ctx.stroke();

      const beadColor = lerpColor([244, 241, 234], [242, 177, 52], mix);
      const head = Math.floor(this.chase) % this.beads;
      for (let i = 0; i < this.beads; i++) {
        const band = i < this.bands ? i : this.beads - 1 - i;
        const v = this.spectrum[band] * amp;
        let glowBead = 0;
        if (this.mode === "thinking") {
          if (still) {
            glowBead = i % 9 === 0 ? 0.8 : 0; // static marks instead of a moving bead
          } else {
            const behind = (head - i + this.beads) % this.beads;
            glowBead = behind < 14 ? 1 - behind / 14 : 0;
          }
        }
        const a = -Math.PI / 2 + (i / this.beads) * Math.PI * 2;
        const r = ringR + v * s * 0.035;
        const x = cx + Math.cos(a) * r;
        const y = cy + Math.sin(a) * r;
        const br = s * (0.0055 + v * 0.011 + glowBead * 0.005);
        ctx.fillStyle = glowBead
          ? rgba([242, 177, 52], 0.35 + glowBead * 0.65)
          : rgba(beadColor, 0.28 + v * 0.72);
        ctx.beginPath();
        ctx.arc(x, y, br, 0, Math.PI * 2);
        ctx.fill();
      }

      // The 12-rayed sun.
      const rays = 12;
      const outer = s * (0.215 + lvl * 0.06 + breath * 0.15);
      const inner = outer * 0.7;
      const ray = lerpColor([236, 239, 247], [220, 20, 60], mix);
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(this.rotation);
      ctx.beginPath();
      for (let k = 0; k < rays * 2; k++) {
        const band = Math.floor(((k >> 1) / rays) * (this.bands * 0.6));
        const extra = k % 2 === 0 ? this.spectrum[band] * amp * s * 0.03 : 0;
        const rr = k % 2 === 0 ? outer + extra : inner;
        const a = (k / (rays * 2)) * Math.PI * 2;
        const px = Math.cos(a) * rr;
        const py = Math.sin(a) * rr;
        if (k === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      const fill = ctx.createRadialGradient(0, 0, inner * 0.2, 0, 0, outer);
      fill.addColorStop(0, rgba(lerpColor([255, 255, 255], [255, 196, 92], mix), 1));
      fill.addColorStop(1, rgba(ray, 1));
      ctx.fillStyle = fill;
      ctx.shadowColor = rgba(ray, 0.6);
      ctx.shadowBlur = s * (0.03 + lvl * 0.05);
      ctx.fill();
      ctx.restore();

      // Core: deep flag-blue disc with a fine snow rim.
      const coreR = inner * 0.78;
      const core = ctx.createRadialGradient(cx, cy - coreR * 0.3, coreR * 0.1, cx, cy, coreR);
      core.addColorStop(0, rgba(lerpColor([22, 74, 170], [165, 14, 45], mix), 1));
      core.addColorStop(1, rgba(lerpColor([0, 40, 110], [90, 8, 30], mix), 1));
      ctx.fillStyle = core;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "rgba(244,241,234,0.55)";
      ctx.lineWidth = Math.max(1, s * 0.004);
      ctx.stroke();

      // A crescent moon rests in the core while the agent is not speaking.
      const moon = 1 - mix;
      if (moon > 0.02) {
        // Horns up, as on the flag: a disc minus a smaller disc shifted upwards.
        const mr = coreR * 0.42;
        const my = cy + mr * 0.15;
        ctx.save();
        ctx.globalAlpha = moon;
        ctx.beginPath();
        ctx.arc(cx, my, mr, 0, Math.PI * 2);
        ctx.clip();
        ctx.beginPath();
        ctx.arc(cx, my, mr, 0, Math.PI * 2);
        ctx.arc(cx, my - mr * 0.5, mr * 0.92, 0, Math.PI * 2);
        ctx.fillStyle = "#f4f1ea";
        ctx.fill("evenodd");
        ctx.restore();
      }
    }
  }

  function lerpColor(a, b, t) {
    return [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t));
  }

  function rgba(c, a) {
    return `rgba(${c[0]},${c[1]},${c[2]},${Math.max(0, Math.min(1, a)).toFixed(3)})`;
  }

  const orb = new Orb($("orb"));

  // ---------------------------------------------------------------- page state

  let config = { access_code_required: false, livekit_configured: true };
  let call = null; // state of the current call, see startCall()
  let audioCtx = null;

  function setStatus(key) {
    const [ne, en] = STATES[key] || STATES.idle;
    ui.statusNe.textContent = ne;
    ui.statusEn.textContent = en;
    ui.body.dataset.state = key;
    orb.setMode(key);
  }

  function setConn(key) {
    ui.body.dataset.conn = key;
    ui.connLabel.textContent = CONN_LABELS[key];
  }

  function showAlert(err) {
    const e =
      err instanceof CallError
        ? err
        : new CallError("अप्रत्याशित समस्या भयो।", `Unexpected error: ${err?.message || err}`);
    ui.alertNe.textContent = e.ne;
    ui.alertEn.textContent = e.en;
    ui.alert.classList.toggle("is-info", e.info);
    ui.alert.hidden = false;
  }

  function clearAlert() {
    ui.alert.hidden = true;
  }

  function setInCall(inCall) {
    ui.callBtn.hidden = inCall;
    ui.endBtn.hidden = !inCall;
    ui.muteBtn.hidden = !inCall;
    ui.accessForm.hidden = inCall || !config.access_code_required;
    if (inCall) ui.body.dataset.incall = "";
    else delete ui.body.dataset.incall;
  }

  function setMuted(muted) {
    ui.muteBtn.dataset.muted = String(muted);
    ui.muteNe.textContent = muted ? "माइक खोल्नुहोस्" : "माइक बन्द";
    ui.muteEn.textContent = muted ? "Unmute" : "Mute";
  }

  function startTimer(c) {
    const started = Date.now();
    const tick = () => {
      const secs = Math.floor((Date.now() - started) / 1000);
      ui.timer.textContent = `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;
    };
    tick();
    c.timerId = setInterval(tick, 1000);
  }

  // ---------------------------------------------------------------- server API

  async function loadConfig() {
    try {
      const r = await fetch("/api/config", { cache: "no-store" });
      if (r.ok) config = await r.json();
    } catch {
      // The token request reports a reachable-server problem with a proper message.
    }
    ui.accessForm.hidden = !config.access_code_required;
    if (!config.livekit_configured) {
      showAlert(
        new CallError(
          "सर्भरमा LiveKit सेटअप गरिएको छैन।",
          "LiveKit is not configured on the server: fill in the livekit section of application.yml.",
        ),
      );
    }
  }

  // ---------------------------------------------------------------- voice

  const VOICE_KEY = "aawaz.voice";

  function selectedVoice() {
    const checked = [...ui.voiceInputs].find((input) => input.checked);
    return checked ? checked.value : "female";
  }

  function restoreVoice() {
    let saved = null;
    try {
      saved = localStorage.getItem(VOICE_KEY);
    } catch {
      // storage blocked (private mode): keep the default
    }
    for (const input of ui.voiceInputs) input.checked = input.value === saved;
    if (![...ui.voiceInputs].some((input) => input.checked)) ui.voiceInputs[0].checked = true;
  }

  /** Tell the agent about the chosen voice; it applies from the next sentence it speaks. */
  async function syncVoice(c) {
    const voice = selectedVoice();
    if (!c?.connected || c.voice === voice) return;
    c.voice = voice;
    try {
      await c.room.localParticipant.setAttributes({ voice });
    } catch (err) {
      console.warn("could not change the voice", err);
    }
  }

  function onVoiceChange() {
    try {
      localStorage.setItem(VOICE_KEY, selectedVoice());
    } catch {
      // storage blocked: the choice still applies to this page
    }
    syncVoice(call);
  }

  async function fetchToken() {
    const body = { voice: selectedVoice() };
    const code = ui.accessInput.value.trim();
    if (code) body.access_code = code;
    let r;
    try {
      r = await fetch("/api/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        cache: "no-store",
      });
    } catch {
      throw new CallError("सर्भरसँग जोडिन सकिएन।", "Could not reach the server. Is it running?");
    }
    if (r.status === 401) {
      config.access_code_required = true;
      ui.accessForm.hidden = false;
      ui.accessInput.setAttribute("aria-invalid", "true");
      throw new CallError("पासकोड मिलेन।", "Wrong access code.");
    }
    if (r.status === 503) {
      throw new CallError(
        "सर्भरमा LiveKit सेटअप गरिएको छैन।",
        "LiveKit is not configured on the server: fill in the livekit section of application.yml.",
      );
    }
    if (!r.ok) {
      throw new CallError("टोकन पाउन सकिएन।", `Could not get a call token (HTTP ${r.status}).`);
    }
    ui.accessInput.removeAttribute("aria-invalid");
    return r.json();
  }

  // ---------------------------------------------------------------- audio

  function ensureAudioContext() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    audioCtx.resume().catch(() => {});
    return audioCtx;
  }

  function makeAnalyser(mediaStreamTrack) {
    if (!audioCtx || !mediaStreamTrack) return null;
    const source = audioCtx.createMediaStreamSource(new MediaStream([mediaStreamTrack]));
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 512;
    analyser.smoothingTimeConstant = 0.55;
    analyser.minDecibels = -85;
    analyser.maxDecibels = -20;
    source.connect(analyser); // analysis only: never routed to the speakers
    analyser._source = source;
    return analyser;
  }

  function dropAnalyser(analyser) {
    try {
      analyser?._source.disconnect();
    } catch {
      // already disconnected
    }
  }

  function micError(err) {
    const name = err?.name || "";
    if (name === "NotAllowedError" || name === "SecurityError") {
      return new CallError(
        "माइक्रोफोन प्रयोग गर्ने अनुमति दिइएन। ब्राउजरको सेटिङमा माइक खोलेर फेरि प्रयास गर्नुहोस्।",
        "Microphone access was blocked. Allow it in your browser's site settings and try again.",
      );
    }
    if (name === "NotFoundError" || name === "OverconstrainedError") {
      return new CallError("माइक्रोफोन भेटिएन।", "No microphone was found on this device.");
    }
    if (name === "NotReadableError") {
      return new CallError(
        "माइक्रोफोन अर्को एपले चलाइरहेको छ।",
        "The microphone is busy in another app. Close it and try again.",
      );
    }
    return new CallError("माइक्रोफोन खोल्न सकिएन।", `Could not open the microphone (${name || err}).`);
  }

  // ---------------------------------------------------------------- transcript

  function clearTranscript() {
    ui.log.replaceChildren(ui.logEmpty);
    ui.logEmpty.hidden = false;
    ui.srLog.replaceChildren();
  }

  function upsertSegment(c, id, who, text, final) {
    text = text.trim();
    let seg = c.segments.get(id);
    if (!seg) {
      if (!text) return;
      ui.logEmpty.hidden = true;
      const li = document.createElement("li");
      li.className = `msg msg-${who}`;
      const label = document.createElement("span");
      label.className = "msg-who";
      label.textContent = who === "agent" ? "सहायक · Agent" : "तपाईं · You";
      const p = document.createElement("p");
      p.className = "msg-text";
      p.lang = "ne";
      li.append(label, p);
      seg = { li, p, final: false, who };
      c.segments.set(id, seg);
      const stick = isNearBottom();
      ui.log.append(li);
      if (stick) scrollToBottom();
    }
    if (seg.final) return;
    const stick = isNearBottom();
    seg.p.textContent = text;
    seg.li.classList.toggle("is-interim", !final);
    if (final) {
      seg.final = true;
      if (text) announce(`${seg.who === "agent" ? "सहायक" : "तपाईं"}: ${text}`);
    }
    if (stick) scrollToBottom();
  }

  function finalizeSegments(c) {
    for (const seg of c.segments.values()) {
      seg.final = true;
      seg.li.classList.remove("is-interim");
    }
  }

  function announce(text) {
    const p = document.createElement("p");
    p.textContent = text;
    ui.srLog.append(p);
    while (ui.srLog.childElementCount > 6) ui.srLog.firstElementChild.remove();
  }

  function isNearBottom() {
    const el = ui.log;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }

  function scrollToBottom() {
    ui.log.scrollTo({ top: ui.log.scrollHeight, behavior: reducedMotion.matches ? "auto" : "smooth" });
  }

  /**
   * AgentSession publishes both sides on the `lk.transcription` topic. The caller's turns
   * arrive as a series of streams that each carry the full text so far (the last one has
   * lk.transcription_final=true); the agent's turn is one stream that grows chunk by chunk
   * in step with its audio. Both share an lk.segment_id per turn, so "replace the turn's text
   * with this stream's text" handles both.
   */
  function onTranscription(c, reader, participantInfo) {
    const info = reader.info;
    const id = info.attributes?.[ATTR_SEGMENT_ID] || info.id;
    const who = participantInfo.identity === c.room.localParticipant.identity ? "user" : "agent";
    (async () => {
      let text = "";
      try {
        for await (const chunk of reader) {
          if (call !== c) return;
          text += chunk;
          upsertSegment(c, id, who, text, false);
        }
      } catch (err) {
        console.warn("transcription stream failed", err);
      }
      if (call !== c) return;
      // Trailer attributes are merged into info once the stream closes.
      const final = info.attributes?.[ATTR_FINAL] === "true" || who === "agent";
      upsertSegment(c, id, who, text, final);
    })();
  }

  // ---------------------------------------------------------------- call lifecycle

  function isAgent(p) {
    return Boolean(p && (p.isAgent || p.attributes?.[ATTR_AGENT_STATE]));
  }

  function onAgentJoined(c, p) {
    if (c.agent) return;
    c.agent = p;
    clearTimeout(c.joinTimer);
    applyAgentState(c);
  }

  function applyAgentState(c) {
    if (call !== c || !c.agent || c.reconnecting) return;
    const state = c.agent.attributes?.[ATTR_AGENT_STATE] || "initializing";
    setStatus(state === "idle" ? "listening" : STATES[state] ? state : "listening");
  }

  function wireRoom(c) {
    const room = c.room;
    const E = LK.RoomEvent;

    room.registerTextStreamHandler(TOPIC_TRANSCRIPTION, (reader, participantInfo) =>
      onTranscription(c, reader, participantInfo),
    );

    room
      .on(E.ParticipantConnected, (p) => {
        if (isAgent(p)) onAgentJoined(c, p);
      })
      .on(E.ParticipantAttributesChanged, (_changed, p) => {
        if (isAgent(p)) {
          onAgentJoined(c, p);
          if (p === c.agent) applyAgentState(c);
        }
      })
      .on(E.TrackSubscribed, (track, _pub, p) => {
        if (track.kind !== LK.Track.Kind.Audio) return;
        const el = track.attach();
        el.dataset.lk = "remote-audio";
        document.body.append(el);
        c.audioEls.push(el);
        if (isAgent(p) || !c.agent) {
          dropAnalyser(c.agentAnalyser);
          c.agentAnalyser = makeAnalyser(track.mediaStreamTrack);
          orb.setSource("agent", c.agentAnalyser);
        }
        if (isAgent(p)) onAgentJoined(c, p);
      })
      .on(E.TrackUnsubscribed, (track) => {
        for (const el of track.detach()) el.remove();
      })
      .on(E.ParticipantDisconnected, (p) => {
        if (p === c.agent) {
          endCall(c, new CallError("सहायकले कल राख्यो।", "The agent ended the call.", { info: true }));
        }
      })
      .on(E.AudioPlaybackStatusChanged, () => {
        if (call === c) ui.unlockBtn.hidden = room.canPlaybackAudio;
      })
      .on(E.Reconnecting, () => {
        c.reconnecting = true;
        setConn("reconnecting");
        setStatus("reconnecting");
      })
      .on(E.Reconnected, () => {
        c.reconnecting = false;
        setConn("connected");
        if (c.agent) applyAgentState(c);
        else setStatus("waiting");
      })
      .on(E.Disconnected, () => {
        // A failed connect() also emits Disconnected; startCall() reports that one itself.
        if (call === c && !c.ending && c.connected) {
          endCall(c, new CallError("जडान टुट्यो।", "The connection was lost."));
        }
      });
  }

  async function startCall() {
    if (call) return;
    clearAlert();
    if (!LK) {
      showAlert(
        new CallError(
          "LiveKit लाइब्रेरी लोड भएन।",
          "The LiveKit client library did not load. Check your network or ad blocker.",
        ),
      );
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      showAlert(
        new CallError(
          "यो पेजमा माइक चलाउन HTTPS चाहिन्छ।",
          "The microphone needs HTTPS (or http://localhost). Open the page over a secure origin.",
        ),
      );
      return;
    }

    if (config.access_code_required && !ui.accessInput.value.trim()) {
      ui.accessInput.setAttribute("aria-invalid", "true");
      ui.accessInput.focus();
      showAlert(new CallError("कृपया पासकोड लेख्नुहोस्।", "Please enter the access code."));
      return;
    }

    const c = {
      room: null,
      agent: null,
      micTrack: null,
      agentAnalyser: null,
      micAnalyser: null,
      audioEls: [],
      segments: new Map(),
      joinTimer: null,
      timerId: null,
      ending: false,
      connected: false,
      reconnecting: false,
    };
    call = c;
    clearTranscript();
    ui.callBtn.disabled = true;
    ui.callBtn.setAttribute("aria-busy", "true");
    setStatus("connecting");
    setConn("connecting");
    // The end button works from now on, so a slow mic prompt or connect can be cancelled.
    setInCall(true);
    setMuted(false);
    ui.endBtn.focus();

    ensureAudioContext(); // inside the click: browsers only allow audio after a gesture

    try {
      // Ask for the mic first, so a refusal does not create a room and dispatch the agent.
      try {
        c.micTrack = await LK.createLocalAudioTrack({
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        });
      } catch (err) {
        throw micError(err);
      }
      if (call !== c) {
        c.micTrack.stop(); // hung up during the mic prompt: endCall() never saw this track
        return;
      }

      c.voice = selectedVoice(); // sent in the token as the caller's `voice` attribute
      const token = await fetchToken();
      if (call !== c) return;

      // The Room is created only now: disconnect() on a never-connected Room is a no-op and
      // would leak the AudioContext that startAudio() acquires. endCall() during connect()
      // aborts it (connect() rejects and call !== c).
      c.room = new LK.Room({ adaptiveStream: true, dynacast: true });
      wireRoom(c);
      await c.room.connect(token.server_url, token.participant_token);
      if (call !== c) return;
      c.connected = true;
      syncVoice(c); // the voice may have been changed while connecting

      await c.room.localParticipant.publishTrack(c.micTrack);
      if (call !== c) return;
      c.micAnalyser = makeAnalyser(c.micTrack.mediaStreamTrack);
      orb.setSource("mic", c.micAnalyser);
      c.room.startAudio().catch(() => {});
      ui.unlockBtn.hidden = c.room.canPlaybackAudio;

      setConn("connected");
      startTimer(c);

      // The agent may have joined (and even started greeting) while connect() was resolving.
      const present = c.agent || [...c.room.remoteParticipants.values()].find(isAgent);
      if (present) {
        onAgentJoined(c, present);
        applyAgentState(c);
      } else {
        setStatus("waiting");
        c.joinTimer = setTimeout(() => {
          if (call === c && !c.agent) {
            endCall(
              c,
              new CallError(
                "सहायक १५ सेकेन्डभित्र आएन। एजेन्ट वर्कर चलिरहेको छ कि छैन जाँच्नुहोस्।",
                "The agent did not join within 15 s. Check that the worker is running (uv run python -m agent dev).",
              ),
            );
          }
        }, AGENT_JOIN_TIMEOUT_MS);
      }
    } catch (err) {
      if (call === c) {
        console.error(err);
        const e =
          err instanceof CallError
            ? err
            : new CallError("कल जोड्न सकिएन।", `Could not connect the call: ${err?.message || err}`);
        await endCall(c, e);
      }
    } finally {
      ui.callBtn.disabled = !config.livekit_configured;
      ui.callBtn.removeAttribute("aria-busy");
    }
  }

  async function endCall(c, err = null) {
    if (!c || c.ending) return;
    c.ending = true;
    clearTimeout(c.joinTimer);
    clearInterval(c.timerId);
    dropAnalyser(c.agentAnalyser);
    dropAnalyser(c.micAnalyser);
    orb.setSource("agent", null);
    orb.setSource("mic", null);
    finalizeSegments(c);
    for (const el of c.audioEls) el.remove();
    try {
      await c.room?.disconnect();
    } catch {
      // already gone
    }
    c.micTrack?.stop();
    if (call === c) call = null;

    setInCall(false);
    setConn("offline");
    ui.unlockBtn.hidden = true;
    if (err) {
      showAlert(err);
      setStatus(err.info ? "ended" : "error");
    } else {
      setStatus("ended");
    }
    if (ui.accessInput.getAttribute("aria-invalid") === "true" && !ui.accessForm.hidden) {
      ui.accessInput.select();
      ui.accessInput.focus();
    } else {
      ui.callBtn.focus();
    }
  }

  async function toggleMute() {
    const c = call;
    if (!c?.micTrack) return;
    const muted = !c.micTrack.isMuted;
    if (muted) await c.micTrack.mute();
    else await c.micTrack.unmute();
    setMuted(muted);
  }

  // ---------------------------------------------------------------- wiring

  ui.callBtn.addEventListener("click", startCall);
  ui.endBtn.addEventListener("click", () => endCall(call));
  ui.muteBtn.addEventListener("click", toggleMute);
  ui.unlockBtn.addEventListener("click", async () => {
    ensureAudioContext();
    try {
      await call?.room?.startAudio();
    } catch {
      // still blocked; the button stays visible
    }
    ui.unlockBtn.hidden = !call?.room || call.room.canPlaybackAudio;
  });
  ui.accessForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    startCall();
  });
  ui.accessInput.addEventListener("input", () => ui.accessInput.removeAttribute("aria-invalid"));
  for (const input of ui.voiceInputs) input.addEventListener("change", onVoiceChange);
  document.addEventListener("keydown", (ev) => {
    // "m" toggles mute during a call (not while typing).
    const typing = ev.target instanceof Element && ev.target.closest("input, textarea");
    const plain = !ev.ctrlKey && !ev.metaKey && !ev.altKey;
    if (plain && (ev.key || "").toLowerCase() === "m" && call?.micTrack && !typing) {
      ev.preventDefault();
      toggleMute();
    }
  });
  window.addEventListener("pagehide", () => {
    call?.room?.disconnect();
  });

  // The AWS wake page (wake/lambda_function.py) forwards here with #code=<access code>. The
  // fragment never reaches the server; drop it from the address bar once read.
  const codeFromWake = new URLSearchParams(location.hash.slice(1)).get("code");
  if (codeFromWake) {
    ui.accessInput.value = codeFromWake;
    history.replaceState(null, "", location.pathname + location.search);
  }

  setConn("offline");
  setStatus("idle");
  restoreVoice();
  loadConfig().then(() => {
    ui.callBtn.disabled = !config.livekit_configured;
  });
})();
