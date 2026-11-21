import logging
import time

import numpy as np
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.core.exceptions import BadAudioError
from app.ml.registry import Transcriber
from app.services.audio import pcm16_to_float32, resample

logger = logging.getLogger(__name__)

# Rates real clients send (telephony, WebRTC, files). Arbitrary rates are rejected: resampling
# between coprime rates (e.g. 191999 -> 16000) builds huge polyphase filters.
SUPPORTED_SAMPLE_RATES = frozenset({8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000})


class AsrService:
    def __init__(self, model: Transcriber, settings: Settings):
        self._model = model
        self._settings = settings

    @staticmethod
    def validate_sample_rate(sample_rate: int) -> None:
        if sample_rate not in SUPPORTED_SAMPLE_RATES:
            rates = ", ".join(str(r) for r in sorted(SUPPORTED_SAMPLE_RATES))
            raise BadAudioError(f"unsupported sample rate {sample_rate}; use one of: {rates}")

    def max_body_bytes(self, sample_rate: int) -> int:
        """Largest accepted body: asr_max_audio_seconds of 16-bit mono audio."""
        return int(self._settings.asr_max_audio_seconds * sample_rate) * 2

    async def transcribe_pcm16(self, body: bytes, sample_rate: int) -> str:
        self.validate_sample_rate(sample_rate)
        audio = pcm16_to_float32(body)
        if audio.size < self._settings.asr_min_audio_seconds * sample_rate:
            return ""
        t0 = time.perf_counter()
        # Resampling and GPU inference both block; keep the event loop free for other requests.
        text = await run_in_threadpool(self._resample_and_transcribe, audio, sample_rate)
        logger.info(
            "asr %.2fs audio @%dHz -> %d chars in %.0f ms",
            audio.size / sample_rate,
            sample_rate,
            len(text),
            (time.perf_counter() - t0) * 1000,
        )
        return text

    def _resample_and_transcribe(self, audio: np.ndarray, sample_rate: int) -> str:
        return self._model.transcribe(resample(audio, sample_rate, self._model.sample_rate))
