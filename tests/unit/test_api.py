import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from app.ml.registry import registry
from app.services.audio import float32_to_pcm16


class FakeAsr:
    sample_rate = 16000

    def __init__(self):
        self.calls: list[np.ndarray] = []

    def transcribe(self, audio: np.ndarray) -> str:
        self.calls.append(audio)
        return "नमस्ते"


class FakeTts:
    sample_rate = 22050
    n_speakers = 2

    def __init__(self):
        self.texts: list[str] = []
        self.calls: list[tuple[int, float]] = []  # (speaker_id, length_scale)

    def synthesize(self, text: str, *, speaker_id: int = 0, length_scale: float = 1.0):
        self.texts.append(text)
        self.calls.append((speaker_id, length_scale))
        return np.full(2205, 0.25, dtype=np.float32)  # 0.1 s


@pytest.fixture
def fakes():
    asr, tts = FakeAsr(), FakeTts()
    registry.asr, registry.tts, registry.ready = asr, tts, True
    yield asr, tts
    registry.asr, registry.tts, registry.ready = None, None, False
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_health_reports_loading_until_ready(client):
    registry.ready = False
    r = client.get("/v1/health")
    assert r.status_code == 503 and r.json()["status"] == "loading"


def test_endpoints_return_503_before_models_load(client):
    registry.ready = False
    r = client.post("/v1/tts/synthesize", json={"text": "नमस्ते"})
    assert r.status_code == 503 and r.json()["error"] == "model_not_ready"


def test_transcribe_resamples_to_model_rate(client, fakes):
    asr, _ = fakes
    pcm = float32_to_pcm16(np.zeros(48000, dtype=np.float32))  # 1 s @ 48 kHz
    r = client.post("/v1/asr/transcribe", params={"sr": 48000}, content=pcm)
    assert r.status_code == 200
    assert r.json() == {"text": "नमस्ते"}
    assert abs(asr.calls[0].size - 16000) <= 1


def test_transcribe_too_short_returns_empty_without_calling_model(client, fakes):
    asr, _ = fakes
    pcm = float32_to_pcm16(np.zeros(160, dtype=np.float32))  # 10 ms
    r = client.post("/v1/asr/transcribe", params={"sr": 16000}, content=pcm)
    assert r.json() == {"text": ""} and asr.calls == []


@pytest.mark.parametrize("sr", [0, -1, 10_000_000, 191_999, 17_000])
def test_transcribe_rejects_bad_sample_rate(client, fakes, sr):
    r = client.post("/v1/asr/transcribe", params={"sr": sr}, content=b"\x00\x00" * 4000)
    assert r.status_code == 400 and r.json()["error"] == "bad_audio"


def test_transcribe_requires_sr(client, fakes):
    assert client.post("/v1/asr/transcribe", content=b"\x00\x00").status_code == 422


def test_synthesize_returns_pcm_at_tts_sr(client, fakes):
    _, tts = fakes
    r = client.post("/v1/tts/synthesize", json={"text": "**नमस्ते** 😊"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-sample-rate"] == "22050"
    assert len(r.content) == 2205 * 2
    assert tts.texts == ["नमस्ते"]  # sanitized before synthesis


def test_synthesize_unspeakable_text_returns_empty_audio(client, fakes):
    _, tts = fakes
    r = client.post("/v1/tts/synthesize", json={"text": "🙂 ***"})
    assert r.status_code == 200 and r.content == b"" and tts.texts == []


def test_synthesize_rejects_overlong_text(client, fakes):
    r = client.post("/v1/tts/synthesize", json={"text": "क" * 1000})
    assert r.status_code == 400 and r.json()["error"] == "bad_text"


def test_api_key_enforced_when_configured(client, fakes):
    app.dependency_overrides[get_settings] = lambda: Settings(
        load_models=False, models_api_key="s3cret"
    )
    body = {"text": "नमस्ते"}
    assert client.post("/v1/tts/synthesize", json=body).status_code == 401
    bad = client.post("/v1/tts/synthesize", json=body, headers={"X-API-Key": "nope"})
    assert bad.status_code == 401
    ok = client.post("/v1/tts/synthesize", json=body, headers={"X-API-Key": "s3cret"})
    assert ok.status_code == 200
    # Health stays open for load balancers / probes.
    assert client.get("/v1/health").status_code == 200


def test_transcribe_rejects_oversized_body_by_content_length(client, fakes):
    asr, _ = fakes
    too_long = b"\x00\x00" * (16000 * 61)  # 61 s @ 16 kHz, limit is 60 s
    r = client.post("/v1/asr/transcribe", params={"sr": 16000}, content=too_long)
    assert r.status_code == 413 and r.json()["error"] == "payload_too_large"
    assert asr.calls == []


def test_transcribe_rejects_oversized_streamed_body(client, fakes):
    # No Content-Length (chunked upload): the limit is enforced while reading.
    def chunks():
        for _ in range(61):
            yield b"\x00\x00" * 16000

    r = client.post("/v1/asr/transcribe", params={"sr": 16000}, content=chunks())
    assert r.status_code == 413


def test_resampling_runs_off_the_event_loop(client, fakes, monkeypatch):
    import asyncio

    import app.services.asr_service as asr_service

    on_loop = []
    real = asr_service.resample

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(asr_service, "resample", spy)
    pcm = float32_to_pcm16(np.zeros(48000, dtype=np.float32))
    assert client.post("/v1/asr/transcribe", params={"sr": 48000}, content=pcm).status_code == 200
    assert on_loop == [False]


def test_non_ascii_api_key_is_rejected_with_401(client, fakes):
    app.dependency_overrides[get_settings] = lambda: Settings(
        load_models=False, models_api_key="s3cret"
    )
    r = client.post(
        "/v1/tts/synthesize",
        json={"text": "नमस्ते"},
        headers={"X-API-Key": "clé".encode("latin-1")},
    )
    assert r.status_code == 401


def test_synthesize_defaults_to_female_voice_at_1_2x(client, fakes):
    _, tts = fakes
    assert client.post("/v1/tts/synthesize", json={"text": "नमस्ते"}).status_code == 200
    speaker, length_scale = tts.calls[-1]
    assert speaker == 0  # female, see common/voices.py
    assert length_scale == pytest.approx(1 / 1.2)


def test_synthesize_uses_requested_voice_and_its_speed(client, fakes):
    _, tts = fakes
    assert (
        client.post("/v1/tts/synthesize", json={"text": "नमस्ते", "voice": "male"}).status_code == 200
    )
    assert tts.calls[-1] == (1, pytest.approx(1.0))
    app.dependency_overrides[get_settings] = lambda: Settings(
        load_models=False, tts_voice="male", tts_male_speed=0.8, tts_female_speed=1.5
    )
    client.post("/v1/tts/synthesize", json={"text": "नमस्ते"})  # server default is now male
    assert tts.calls[-1] == (1, pytest.approx(1 / 0.8))
    client.post("/v1/tts/synthesize", json={"text": "नमस्ते", "voice": "female"})
    assert tts.calls[-1] == (0, pytest.approx(1 / 1.5))


def test_synthesize_rejects_unknown_voice(client, fakes):
    _, tts = fakes
    r = client.post("/v1/tts/synthesize", json={"text": "नमस्ते", "voice": "robot"})
    assert r.status_code == 422 and tts.calls == []


def test_speed_out_of_range_is_refused():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(load_models=False, tts_female_speed=5)
