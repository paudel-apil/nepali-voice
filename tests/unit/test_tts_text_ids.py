"""espeak-ng (via Matcha's module-global phonemizer) is not thread-safe; calls must not overlap."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("matcha", reason="model-server extras not installed")

import matcha.text  # noqa: E402

from app.ml.tts_model import text_to_ids  # noqa: E402


def test_phonemizer_calls_never_overlap(monkeypatch):
    active, max_active = 0, 0
    guard = threading.Lock()

    def fake_text_to_sequence(text, cleaners):
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.01)
        with guard:
            active -= 1
        return [1, 2, 3], text

    monkeypatch.setattr(matcha.text, "text_to_sequence", fake_text_to_sequence)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(text_to_ids, ["नमस्ते"] * 16))
    assert results == [[1, 2, 3]] * 16
    assert max_active == 1
