"""Fine-tuned IndicConformer (AI4Bharat NeMo fork, hybrid RNNT/CTC with per-language heads)."""

import logging
import os
import tempfile
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)

# tmpfs keeps the temp-file round trip (the fork's transcribe() only takes paths) in memory.
_TMP_DIR = "/dev/shm" if os.path.isdir("/dev/shm") else None


class AsrModel:
    def __init__(
        self, model_path: Path, *, device: str, language: str, decoder: str, sample_rate: int
    ):
        import nemo.collections.asr as nemo_asr  # heavy import, keep it lazy

        if not model_path.is_file():
            raise FileNotFoundError(f"ASR model not found: {model_path}")
        logger.info("loading ASR model %s on %s", model_path, device)
        self._model = nemo_asr.models.ASRModel.restore_from(str(model_path), map_location=device)
        self._model.eval()
        if hasattr(self._model, "cur_decoder"):
            self._model.cur_decoder = decoder
        self.language = language
        self.sample_rate = sample_rate
        self._lock = threading.Lock()

    def transcribe(self, audio: np.ndarray) -> str:
        """Mono float32 audio at `self.sample_rate` -> transcript."""
        with tempfile.NamedTemporaryFile(suffix=".wav", dir=_TMP_DIR) as f:
            sf.write(f.name, audio, self.sample_rate, subtype="PCM_16")
            with self._lock:
                out = self._model.transcribe(
                    [f.name], batch_size=1, language_id=self.language, verbose=False
                )
        # RNNT returns (best_hypotheses, all_hypotheses); items may be str or Hypothesis.
        if isinstance(out, tuple):
            out = out[0]
        first = out[0] if out else ""
        text = first if isinstance(first, str) else getattr(first, "text", "")
        return text.strip()
