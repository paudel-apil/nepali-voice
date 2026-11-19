"""The patched Matcha text frontend must match how the Nepali checkpoint was trained."""

import pytest

pytest.importorskip("matcha", reason="model-server extras not installed")

from matcha.text import text_to_sequence  # noqa: E402
from matcha.text.symbols import symbols  # noqa: E402


def test_symbol_table_matches_checkpoint():
    # 178 upstream symbols + 6 Nepali nasal symbols; the checkpoint's n_vocab is 184.
    assert len(symbols) == 184
    assert symbols[178:] == ["ã", "ẽ", "ĩ", "õ", "ũ", "̃"]


def test_nasal_vowels_map_to_extra_symbols():
    ids, clean = text_to_sequence("गाउँ पाँच", ["nepali_cleaners"])
    assert "ũ" in clean and "ã" in clean
    assert max(ids) >= 178


def test_danda_and_ascii_digits_are_normalised():
    _, clean = text_to_sequence("मसँग 25 रुपैयाँ छ।", ["nepali_cleaners"])
    assert clean.endswith(".")
    assert "twenty" not in clean and "fɪ" not in clean  # read in Nepali, not English


def test_every_output_symbol_is_in_vocabulary():
    text = "“उद्धरण” — ‘एक’ (दुई) [तीन]; ज्ञान क्षेत्र श्री ऋषि! हिँड्नु?"
    ids, _ = text_to_sequence(text, ["nepali_cleaners"])
    assert ids and all(0 <= i < len(symbols) for i in ids)
