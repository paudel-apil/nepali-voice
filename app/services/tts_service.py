import logging
import time
from functools import partial

from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.core.exceptions import BadTextError
from app.ml.registry import Synthesizer
from app.services.audio import float32_to_pcm16, resample
from app.services.text import sanitize_for_speech
from common.voices import SPEAKER_IDS, Voice

logger = logging.getLogger(__name__)


class TtsService:
    def __init__(self, model: Synthesizer, settings: Settings):
        self._model = model
        self._settings = settings

    async def synthesize_pcm16(self, text: str, voice: Voice | None = None) -> bytes:
        """Text -> 16-bit mono PCM at settings.tts_sr, in `voice` (default settings.tts_voice)
        at that voice's configured speed. Unspeakable input yields empty audio."""
        voice = voice or self._settings.tts_voice
        speed = self._settings.tts_speed(voice)
        clean = sanitize_for_speech(text)
        if len(clean) > self._settings.tts_max_chars:
            raise BadTextError(
                f"text too long ({len(clean)} chars, max {self._settings.tts_max_chars}); "
                "send one sentence at a time"
            )
        if not clean:
            return b""
        t0 = time.perf_counter()
        audio = await run_in_threadpool(
            partial(
                self._model.synthesize,
                clean,
                speaker_id=SPEAKER_IDS[voice],
                length_scale=1.0 / speed,
            )
        )
        model_sr = self._model.sample_rate or self._settings.tts_sr
        audio = resample(audio, model_sr, self._settings.tts_sr)
        logger.info(
            "tts %s x%.2f, %d chars -> %.2fs audio in %.0f ms",
            voice,
            speed,
            len(clean),
            audio.size / self._settings.tts_sr,
            (time.perf_counter() - t0) * 1000,
        )
        return float32_to_pcm16(audio)
