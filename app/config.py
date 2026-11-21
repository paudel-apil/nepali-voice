from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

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
    tts_speaker_id: int = 0
    tts_n_timesteps: int = 10
    tts_temperature: float = 0.667
    tts_length_scale: float = 0.833  # 1/1.2: speak 1.2x faster than the model default
    tts_denoiser_strength: float = 0.00025
    tts_max_chars: int = 600

    @field_validator("asr_model_path", "tts_ckpt_path", "tts_vocoder_path")
    @classmethod
    def _relative_to_project_root(cls, p: Path) -> Path:
        return p if p.is_absolute() else PROJECT_ROOT / p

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
