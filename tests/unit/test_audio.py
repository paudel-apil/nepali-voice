import numpy as np
import pytest

from app.core.exceptions import BadAudioError
from app.services.audio import float32_to_pcm16, pcm16_to_float32, resample


def test_pcm_roundtrip_preserves_signal():
    t = np.linspace(0, 1, 16000, dtype=np.float32)
    x = 0.5 * np.sin(2 * np.pi * 440 * t)
    y = pcm16_to_float32(float32_to_pcm16(x))
    assert y.dtype == np.float32
    assert np.max(np.abs(x - y)) < 1e-4


def test_float_to_pcm_clips_out_of_range():
    pcm = float32_to_pcm16(np.array([2.0, -2.0], dtype=np.float32))
    assert list(np.frombuffer(pcm, dtype="<i2")) == [32767, -32767]


def test_odd_byte_count_is_rejected():
    with pytest.raises(BadAudioError):
        pcm16_to_float32(b"\x00\x01\x02")


@pytest.mark.parametrize("src,dst", [(48000, 16000), (22050, 16000), (16000, 22050)])
def test_resample_length(src, dst):
    x = np.zeros(src, dtype=np.float32)  # one second
    assert abs(resample(x, src, dst).size - dst) <= 1


def test_resample_same_rate_is_noop():
    x = np.arange(10, dtype=np.float32)
    assert resample(x, 16000, 16000) is x
