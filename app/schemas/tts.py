from pydantic import BaseModel, Field

from common.voices import Voice


class SynthesisRequest(BaseModel):
    text: str = Field(..., description="Nepali text, ideally one sentence")
    voice: Voice | None = Field(
        default=None,
        description="'female' or 'male'; omitted means the server's tts_voice. "
        "Each voice speaks at its configured speed (tts_female_speed / tts_male_speed).",
    )
