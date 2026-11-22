"""TTS voices, shared by the model server, the agent and the call page's token server.

The speaker ids are fixed by the TTS checkpoint (tts/last.ckpt has 2 speakers). Measured median
pitch: speaker 0 about 230 Hz (female), speaker 1 about 116 Hz (male).
"""

from typing import Literal

Voice = Literal["female", "male"]

SPEAKER_IDS: dict[str, int] = {"female": 0, "male": 1}
DEFAULT_VOICE: Voice = "female"

# LiveKit participant attribute the call page sets to the caller's chosen voice. The agent reads
# it before each sentence, so changing it mid-call switches the voice from the next sentence on.
VOICE_ATTRIBUTE = "voice"


def parse_voice(value: object) -> Voice | None:
    """The voice name if `value` is a known voice, else None."""
    return value if value in SPEAKER_IDS else None  # type: ignore[return-value]
