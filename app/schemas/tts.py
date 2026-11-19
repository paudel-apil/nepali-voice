from pydantic import BaseModel, Field


class SynthesisRequest(BaseModel):
    text: str = Field(..., description="Nepali text, ideally one sentence")
