from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class AgentSettings(BaseSettings):
    """Agent worker settings. LIVEKIT_* and ANTHROPIC_API_KEY are read by the SDKs directly."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env.local", env_file_encoding="utf-8", extra="ignore"
    )

    models_url: str = "http://localhost:9000"
    models_api_key: str | None = None
    # Must match the model server's TTS_SR (22050 for the current checkpoint).
    tts_sr: int = 22050
    stt_timeout_s: float = 10.0
    tts_timeout_s: float = 15.0

    llm_model: str = "claude-opus-5-5"
    # Lower effort = faster first token; a phone conversation rarely needs deep reasoning.
    llm_effort: str = "low"
    llm_max_tokens: int = 2048

    min_endpointing_delay: float = 0.6
    max_endpointing_delay: float = 3.0
    max_call_duration_s: float = 15 * 60


@lru_cache
def get_agent_settings() -> AgentSettings:
    return AgentSettings()
