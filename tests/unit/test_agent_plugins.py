import httpx
import numpy as np
import pytest
import respx
from livekit import rtc
from livekit.agents import APIConnectOptions, APIStatusError

from agent.plugins.nepali_stt import NepaliSTT
from agent.plugins.nepali_tts import NepaliTTS

BASE = "http://models.test"
NO_RETRY = APIConnectOptions(max_retry=0, timeout=5)


def _frame(samples: int, sr: int = 48000) -> rtc.AudioFrame:
    data = (np.ones(samples, dtype=np.int16) * 1000).tobytes()
    return rtc.AudioFrame(data=data, sample_rate=sr, num_channels=1, samples_per_channel=samples)


@respx.mock
async def test_stt_posts_pcm_with_sample_rate_and_returns_final_transcript():
    route = respx.post(f"{BASE}/v1/asr/transcribe").mock(
        return_value=httpx.Response(200, json={"text": "नमस्ते"})
    )
    stt = NepaliSTT(base_url=BASE, api_key="k")
    event = await stt.recognize([_frame(480), _frame(480)], conn_options=NO_RETRY)
    await stt.aclose()

    req = route.calls.last.request
    assert req.url.params["sr"] == "48000"
    assert req.headers["x-api-key"] == "k"
    assert len(req.content) == 960 * 2  # frames combined, 16-bit mono
    assert event.alternatives[0].text == "नमस्ते"
    assert event.alternatives[0].language == "ne"


@respx.mock
async def test_stt_downmixes_stereo_to_mono():
    route = respx.post(f"{BASE}/v1/asr/transcribe").mock(
        return_value=httpx.Response(200, json={"text": ""})
    )
    left_right = np.tile(np.array([1000, 3000], dtype=np.int16), 480)  # 480 stereo samples
    frame = rtc.AudioFrame(
        data=left_right.tobytes(), sample_rate=48000, num_channels=2, samples_per_channel=480
    )
    stt = NepaliSTT(base_url=BASE)
    await stt.recognize([frame], conn_options=NO_RETRY)
    await stt.aclose()

    sent = np.frombuffer(route.calls.last.request.content, dtype=np.int16)
    assert sent.size == 480 and np.all(sent == 2000)


@respx.mock
async def test_stt_raises_status_error_on_server_failure():
    respx.post(f"{BASE}/v1/asr/transcribe").mock(return_value=httpx.Response(503, text="loading"))
    stt = NepaliSTT(base_url=BASE)
    with pytest.raises(APIStatusError):
        await stt.recognize([_frame(480)], conn_options=NO_RETRY)
    await stt.aclose()


@respx.mock
async def test_tts_emits_server_pcm_as_audio_frames():
    pcm = (np.ones(22050, dtype=np.int16) * 500).tobytes()  # 1 s @ 22.05 kHz
    route = respx.post(f"{BASE}/v1/tts/synthesize").mock(
        return_value=httpx.Response(200, content=pcm, headers={"X-Sample-Rate": "22050"})
    )
    tts = NepaliTTS(base_url=BASE, sample_rate=22050)
    frames = [ev.frame async for ev in tts.synthesize("नमस्ते", conn_options=NO_RETRY)]
    await tts.aclose()

    assert route.calls.last.request.content.decode() == '{"text":"नमस्ते"}'
    assert all(f.sample_rate == 22050 and f.num_channels == 1 for f in frames)
    # All server audio is played; the emitter may pad the final frame with a little silence.
    total = sum(f.samples_per_channel for f in frames)
    assert 22050 <= total <= 22050 + 0.05 * 22050


@respx.mock
async def test_tts_rejects_sample_rate_mismatch():
    respx.post(f"{BASE}/v1/tts/synthesize").mock(
        return_value=httpx.Response(200, content=b"\x00\x00", headers={"X-Sample-Rate": "24000"})
    )
    tts = NepaliTTS(base_url=BASE, sample_rate=22050)
    with pytest.raises(APIStatusError, match="TTS_SR"):
        async for _ in tts.synthesize("नमस्ते", conn_options=NO_RETRY):
            pass
    await tts.aclose()


@respx.mock
async def test_tts_request_uses_session_timeout():
    route = respx.post(f"{BASE}/v1/tts/synthesize").mock(
        return_value=httpx.Response(200, content=b"\x00\x00" * 2205)
    )
    tts = NepaliTTS(base_url=BASE, sample_rate=22050)
    opts = APIConnectOptions(max_retry=0, timeout=15)
    _ = [ev async for ev in tts.synthesize("नमस्ते", conn_options=opts)]
    await tts.aclose()
    assert route.calls.last.request.extensions["timeout"]["read"] == 15


@respx.mock
async def test_stt_request_uses_session_timeout():
    route = respx.post(f"{BASE}/v1/asr/transcribe").mock(
        return_value=httpx.Response(200, json={"text": ""})
    )
    stt = NepaliSTT(base_url=BASE)
    await stt.recognize([_frame(480)], conn_options=APIConnectOptions(max_retry=0, timeout=7))
    await stt.aclose()
    assert route.calls.last.request.extensions["timeout"]["read"] == 7


@respx.mock
async def test_tts_unspeakable_text_yields_silence_without_request():
    route = respx.post(f"{BASE}/v1/tts/synthesize")
    tts = NepaliTTS(base_url=BASE, sample_rate=22050)
    frames = [ev.frame async for ev in tts.synthesize("😊 **", conn_options=NO_RETRY)]
    await tts.aclose()
    assert not route.called
    assert frames and all(not any(f.data) for f in frames)  # silence, no error raised


@respx.mock
async def test_tts_empty_server_audio_yields_silence_not_error():
    respx.post(f"{BASE}/v1/tts/synthesize").mock(
        return_value=httpx.Response(200, content=b"", headers={"X-Sample-Rate": "22050"})
    )
    tts = NepaliTTS(base_url=BASE, sample_rate=22050)
    frames = [ev.frame async for ev in tts.synthesize("नमस्ते", conn_options=NO_RETRY)]
    await tts.aclose()
    assert frames and all(not any(f.data) for f in frames)


@respx.mock
async def test_tts_sends_the_current_voice_per_sentence():
    import json

    pcm = (np.ones(2205, dtype=np.int16) * 500).tobytes()
    route = respx.post(f"{BASE}/v1/tts/synthesize").mock(
        return_value=httpx.Response(200, content=pcm, headers={"X-Sample-Rate": "22050"})
    )
    current = {"voice": "male"}
    tts = NepaliTTS(base_url=BASE, sample_rate=22050, voice=lambda: current["voice"])
    _ = [ev async for ev in tts.synthesize("नमस्ते", conn_options=NO_RETRY)]
    assert json.loads(route.calls.last.request.content) == {"text": "नमस्ते", "voice": "male"}

    current["voice"] = "female"  # changed mid-call: applies to the next sentence
    _ = [ev async for ev in tts.synthesize("धन्यवाद", conn_options=NO_RETRY)]
    assert json.loads(route.calls.last.request.content)["voice"] == "female"

    current["voice"] = "robot"  # unknown values are not forwarded: server default applies
    _ = [ev async for ev in tts.synthesize("धन्यवाद", conn_options=NO_RETRY)]
    assert "voice" not in json.loads(route.calls.last.request.content)
    await tts.aclose()
