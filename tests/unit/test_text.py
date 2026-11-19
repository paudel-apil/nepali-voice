import pytest

from app.services.text import sanitize_for_speech


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("**नमस्ते!** 😊", "नमस्ते!"),
        ("[सहयोग](https://example.com) चाहिन्छ?", "सहयोग चाहिन्छ?"),
        ("- पहिलो\n- दोस्रो", "पहिलो दोस्रो"),
        ("1. एक\n2) दुई", "एक दुई"),
        ("हेर्नुहोस् https://example.com/x यहाँ", "हेर्नुहोस् यहाँ"),
        ("  धेरै    खाली   ठाउँ ", "धेरै खाली ठाउँ"),
        ("🙂 ***", ""),
    ],
)
def test_sanitize_for_speech(raw, expected):
    assert sanitize_for_speech(raw) == expected


def test_keeps_devanagari_marks():
    # Chandrabindu, anusvara, virama and danda must survive.
    text = "गाउँ हिंड्नु क्षेत्र।"
    assert sanitize_for_speech(text) == text
