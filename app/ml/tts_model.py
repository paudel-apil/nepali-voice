"""Matcha-TTS (Nepali checkpoint) + HiFi-GAN vocoder.

Requires the patched Matcha-TTS in vendor/ (nepali_cleaners + 6 extra symbols); see
patches/matcha-nepali.patch.
"""

import logging
import threading
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

CLEANERS = ["nepali_cleaners"]

# Matcha's cleaners use one module-global espeak-ng phonemizer (ctypes, global C state), which
# is not thread-safe; requests arrive on several threadpool threads.
_PHONEMIZER_LOCK = threading.Lock()


def text_to_ids(text: str) -> list[int]:
    """Nepali text -> symbol ids (phonemized with espeak-ng), serialized across threads."""
    from matcha.text import text_to_sequence

    with _PHONEMIZER_LOCK:
        ids, _ = text_to_sequence(text, CLEANERS)
    return ids


def _checkpoint_sample_rate(ckpt_path: Path) -> int:
    """Training sample rate, stored by Lightning with the datamodule hyperparameters."""
    import torch

    ckpt = torch.load(str(ckpt_path), map_location="cpu", mmap=True, weights_only=False)
    return int(ckpt["datamodule_hyper_parameters"]["sample_rate"])


class TtsModel:
    def __init__(
        self,
        ckpt_path: Path,
        vocoder_path: Path,
        *,
        device: str,
        n_timesteps: int,
        temperature: float,
        denoiser_strength: float,
    ):
        import torch
        from matcha.hifigan.config import v1
        from matcha.hifigan.denoiser import Denoiser
        from matcha.hifigan.env import AttrDict
        from matcha.hifigan.models import Generator
        from matcha.models.matcha_tts import MatchaTTS
        from matcha.text.symbols import symbols

        for p in (ckpt_path, vocoder_path):
            if not p.is_file():
                raise FileNotFoundError(f"TTS file not found: {p}")

        self._torch = torch
        self.device = torch.device(device)
        logger.info("loading Matcha-TTS %s on %s", ckpt_path, device)
        self._model = MatchaTTS.load_from_checkpoint(str(ckpt_path), map_location=self.device)
        self._model.eval()

        n_vocab = self._model.hparams.n_vocab
        if n_vocab != len(symbols):
            raise RuntimeError(
                f"checkpoint expects {n_vocab} symbols but matcha.text.symbols has {len(symbols)}; "
                "is the Nepali Matcha patch applied (scripts/setup_vendor.sh)?"
            )
        self.n_speakers = max(int(self._model.hparams.n_spks), 1)
        self.sample_rate = _checkpoint_sample_rate(ckpt_path)

        logger.info("loading HiFi-GAN vocoder %s", vocoder_path)
        self._vocoder = Generator(AttrDict(v1)).to(self.device)
        state = torch.load(str(vocoder_path), map_location=self.device, weights_only=False)
        self._vocoder.load_state_dict(state["generator"])
        self._vocoder.eval()
        self._vocoder.remove_weight_norm()
        self._denoiser = Denoiser(self._vocoder, mode="zeros")

        self._n_timesteps = n_timesteps
        self._temperature = temperature
        self._denoiser_strength = denoiser_strength
        self._lock = threading.Lock()

    def synthesize(
        self, text: str, *, speaker_id: int = 0, length_scale: float = 1.0
    ) -> np.ndarray:
        """Nepali text -> mono float32 audio at the checkpoint's sample rate (22050 Hz).

        `length_scale` is 1/speed: 1.0 is the natural pace, 1/1.2 is 20 % faster.
        """
        from matcha.utils.utils import intersperse

        torch = self._torch
        if not 0 <= speaker_id < self.n_speakers:
            raise ValueError(f"speaker id {speaker_id} out of range (model has {self.n_speakers})")
        spks = torch.tensor([speaker_id], device=self.device) if self.n_speakers > 1 else None
        ids = text_to_ids(text)
        if not ids:
            return np.zeros(0, dtype=np.float32)
        x = torch.tensor(intersperse(ids, 0), dtype=torch.long, device=self.device)[None]
        x_lengths = torch.tensor([x.shape[-1]], dtype=torch.long, device=self.device)
        with self._lock, torch.inference_mode():
            out = self._model.synthesise(
                x,
                x_lengths,
                n_timesteps=self._n_timesteps,
                temperature=self._temperature,
                spks=spks,
                length_scale=length_scale,
            )
            audio = self._vocoder(out["mel"]).clamp(-1, 1)
            audio = self._denoiser(audio.squeeze(), strength=self._denoiser_strength)
        return audio.squeeze().float().cpu().numpy()
