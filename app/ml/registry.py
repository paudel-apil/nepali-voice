"""Load each model once per process, warm it up, and hand it to the services."""

import logging
import time
from typing import Protocol

import numpy as np

from app.config import Settings
from app.core.exceptions import ModelNotReadyError
from app.services.audio import resample
from common.voices import DEFAULT_VOICE, SPEAKER_IDS

logger = logging.getLogger(__name__)

WARMUP_TEXT = "नमस्ते, तपाईंलाई कस्तो छ?"


class Transcriber(Protocol):
    sample_rate: int

    def transcribe(self, audio: np.ndarray) -> str: ...


class Synthesizer(Protocol):
    sample_rate: int | None
    n_speakers: int

    def synthesize(
        self, text: str, *, speaker_id: int = 0, length_scale: float = 1.0
    ) -> np.ndarray: ...


class ModelRegistry:
    def __init__(self) -> None:
        self.asr: Transcriber | None = None
        self.tts: Synthesizer | None = None
        self.ready = False

    def load_all(self, settings: Settings) -> None:
        from app.ml.asr_model import AsrModel
        from app.ml.tts_model import TtsModel

        self.asr = AsrModel(
            settings.asr_model_path,
            device=settings.device,
            language=settings.asr_language,
            decoder=settings.asr_decoder,
            sample_rate=settings.asr_sample_rate,
        )
        self.tts = TtsModel(
            settings.tts_ckpt_path,
            settings.tts_vocoder_path,
            device=settings.device,
            n_timesteps=settings.tts_n_timesteps,
            temperature=settings.tts_temperature,
            denoiser_strength=settings.tts_denoiser_strength,
        )
        if self.tts.sample_rate and self.tts.sample_rate != settings.tts_sr:
            raise RuntimeError(
                f"TTS_SR={settings.tts_sr} but the TTS checkpoint was trained at "
                f"{self.tts.sample_rate} Hz; set TTS_SR={self.tts.sample_rate} on the model "
                "server and in the agent"
            )
        missing = {v: i for v, i in SPEAKER_IDS.items() if i >= self.tts.n_speakers}
        if missing:
            raise RuntimeError(
                f"the TTS checkpoint has {self.tts.n_speakers} speaker(s) but common/voices.py "
                f"maps {missing}; update SPEAKER_IDS for this checkpoint"
            )
        self.warmup()

    def warmup(self) -> None:
        """First CUDA calls are slow (kernel selection, allocator); pay that before real calls."""
        assert self.asr is not None and self.tts is not None
        for _ in range(2):
            t0 = time.perf_counter()
            audio = self.tts.synthesize(WARMUP_TEXT, speaker_id=SPEAKER_IDS[DEFAULT_VOICE])
            t1 = time.perf_counter()
            text = self.asr.transcribe(
                resample(audio, self.tts.sample_rate or 22050, self.asr.sample_rate)
            )
            t2 = time.perf_counter()
        logger.info(
            "warm-up done: tts %.0f ms, asr %.0f ms, round-trip transcript %r",
            (t1 - t0) * 1000,
            (t2 - t1) * 1000,
            text,
        )
        self.ready = True

    def get_asr(self) -> Transcriber:
        if not self.ready or self.asr is None:
            raise ModelNotReadyError("ASR model is not loaded yet")
        return self.asr

    def get_tts(self) -> Synthesizer:
        if not self.ready or self.tts is None:
            raise ModelNotReadyError("TTS model is not loaded yet")
        return self.tts


registry = ModelRegistry()
