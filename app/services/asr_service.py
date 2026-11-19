import logging
import time

from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.core.exceptions import BadAudioError
from app.ml.registry import Transcriber
from app.services.audio import pcm16_to_float32, resample

logger = logging.getLogger(__name__)

MAX_SAMPLE_RATE = 192_000


class AsrService:
    def __init__(self, model: Transcriber, settings: Settings):
        self._model = model
        self._settings = settings

    async def transcribe_pcm16(self, body: bytes, sample_rate: int) -> str:
        if not 0 < sample_rate <= MAX_SAMPLE_RATE:
            raise BadAudioError(f"sample rate must be in (0, {MAX_SAMPLE_RATE}], got {sample_rate}")
        audio = pcm16_to_float32(body)
        if audio.size < self._settings.asr_min_audio_seconds * sample_rate:
            return ""
        t0 = time.perf_counter()
        audio = resample(audio, sample_rate, self._model.sample_rate)
        # GPU inference blocks; keep the event loop free for other requests.
        text = await run_in_threadpool(self._model.transcribe, audio)
        logger.info(
            "asr %.2fs audio @%dHz -> %d chars in %.0f ms",
            audio.size / self._model.sample_rate,
            sample_rate,
            len(text),
            (time.perf_counter() - t0) * 1000,
        )
        return text
