"""PCM conversion and resampling. Pure numpy/scipy so it is testable without torch."""

from math import gcd

import numpy as np
from scipy.signal import resample_poly

from app.core.exceptions import BadAudioError


def pcm16_to_float32(data: bytes) -> np.ndarray:
    """Little-endian int16 mono PCM bytes -> float32 in [-1, 1]."""
    if len(data) % 2:
        raise BadAudioError("PCM body has an odd number of bytes; expected 16-bit samples")
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def float32_to_pcm16(audio: np.ndarray) -> bytes:
    """float32 in [-1, 1] -> little-endian int16 mono PCM bytes."""
    clipped = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def resample(audio: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr <= 0 or dst_sr <= 0:
        raise BadAudioError(f"invalid sample rate {src_sr} -> {dst_sr}")
    if src_sr == dst_sr or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    g = gcd(src_sr, dst_sr)
    return resample_poly(audio, dst_sr // g, src_sr // g).astype(np.float32)
