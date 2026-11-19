"""Real-model round trip: TTS speaks Nepali, ASR transcribes it back.

Run with: uv run pytest -m gpu
"""

import re

import pytest

pytestmark = pytest.mark.gpu

torch = pytest.importorskip("torch")

SENTENCES = [
    "म नेपाली भाषा बोल्छु।",
    "आज मौसम धेरै राम्रो छ।",
    "तपाईंलाई के सहयोग चाहिन्छ?",
]


@pytest.fixture(scope="module")
def loaded_registry():
    if not torch.cuda.is_available():
        pytest.skip("CUDA not available")
    from app.config import Settings
    from app.ml.registry import ModelRegistry

    settings = Settings(load_models=True)
    for p in (settings.asr_model_path, settings.tts_ckpt_path, settings.tts_vocoder_path):
        if not p.is_file():
            pytest.skip(f"model file missing: {p}")
    reg = ModelRegistry()
    reg.load_all(settings)
    return reg


def _cer(ref: str, hyp: str) -> float:
    import jiwer

    norm = lambda s: re.sub(r"[।?!,.\s]+", " ", s).strip()  # noqa: E731
    return jiwer.cer(norm(ref), norm(hyp))


def test_tts_asr_round_trip(loaded_registry):
    from app.services.audio import resample

    tts, asr = loaded_registry.get_tts(), loaded_registry.get_asr()
    assert tts.sample_rate == 22050
    cers = []
    for s in SENTENCES:
        audio = tts.synthesize(s)
        assert audio.size > 0.3 * tts.sample_rate
        hyp = asr.transcribe(resample(audio, tts.sample_rate, asr.sample_rate))
        assert re.search(r"[ऀ-ॿ]", hyp), f"no Devanagari in {hyp!r}"
        cers.append(_cer(s, hyp))
    assert sum(cers) / len(cers) < 0.15, cers
