from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from common.voices import DEFAULT_VOICE, Voice
from common.yaml_config import PROJECT_ROOT, YamlSectionsSource


class Settings(BaseSettings):
    """Model server settings, from the `model_server` and `shared` sections of application.yml.

    Environment variables with the same (upper-case) names override the file.
    """

    model_config = SettingsConfigDict(extra="ignore")

    device: str = "cuda"
    # Load models at startup. Tests turn this off and inject fakes.
    load_models: bool = True
    # Optional shared secret; when set, every /v1 request must send it as `X-API-Key`.
    models_api_key: str | None = None
    log_level: str = "INFO"

    # ASR: fine-tuned multilingual IndicConformer (hybrid RNNT/CTC).
    asr_model_path: Path = PROJECT_ROOT / "asr" / "indicconformer_ne_full_ft.nemo"
    asr_language: str = "ne"
    asr_decoder: Literal["rnnt", "ctc"] = "rnnt"
    asr_sample_rate: int = 16000
    # Shorter clips than this are treated as silence and return "".
    asr_min_audio_seconds: float = 0.15
    # Longer uploads are rejected with 413 (one VAD utterance is normally a few seconds).
    asr_max_audio_seconds: float = 60.0

    # TTS: Matcha-TTS acoustic model + HiFi-GAN vocoder.
    tts_ckpt_path: Path = PROJECT_ROOT / "tts" / "last.ckpt"
    tts_vocoder_path: Path = PROJECT_ROOT / "tts" / "hifigan_univ_v1"
    tts_sr: int = 22050
    # Voice used when a request names none (e.g. phone callers); see common/voices.py.
    tts_voice: Voice = DEFAULT_VOICE
    # Speaking speed per voice: 1.0 is the model's natural pace, 1.2 is 20 % faster.
    tts_female_speed: float = Field(1.2, ge=0.5, le=2.0)
    tts_male_speed: float = Field(1.0, ge=0.5, le=2.0)
    tts_n_timesteps: int = 10
    tts_temperature: float = 0.667
    tts_denoiser_strength: float = 0.00025
    tts_max_chars: int = 600

    @field_validator("asr_model_path", "tts_ckpt_path", "tts_vocoder_path")
    @classmethod
    def _relative_to_project_root(cls, p: Path) -> Path:
        return p if p.is_absolute() else PROJECT_ROOT / p

    def tts_speed(self, voice: Voice) -> float:
        return self.tts_female_speed if voice == "female" else self.tts_male_speed

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        yaml_source = YamlSectionsSource(settings_cls, {"model_server": "", "shared": ""})
        return init_settings, env_settings, yaml_source


@lru_cache
def get_settings() -> Settings:
    return Settings()
