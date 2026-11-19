"""Make LLM output safe to speak: the TTS would otherwise read markdown and symbols aloud."""

import re
import unicodedata

_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_MD_MARKUP = re.compile(r"[*_`#>|~]+")
_LIST_BULLET = re.compile(r"^[ \t]*(?:[-•]|\d+[.)])[ \t]+", re.MULTILINE)
_WHITESPACE = re.compile(r"\s+")


def _is_speakable(ch: str) -> bool:
    if ch.isspace():  # newlines are control chars (Cc) but separate words
        return True
    cat = unicodedata.category(ch)
    # Letters, marks (Devanagari vowel signs, virama, chandrabindu), digits, spaces, punctuation.
    # Drops emoji and other symbols (So, Sk, Sm, Sc) and control characters.
    return cat[0] in "LMNPZ"


def sanitize_for_speech(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub("", text)
    text = _LIST_BULLET.sub("", text)
    text = _MD_MARKUP.sub(" ", text)
    text = "".join(ch for ch in text if _is_speakable(ch))
    return _WHITESPACE.sub(" ", text).strip()
