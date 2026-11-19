from functools import lru_cache

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from common.yaml_config import YamlSectionsSource, config_path


class MissingSettingError(RuntimeError):
    pass


class AgentSettings(BaseSettings):
    """Agent worker settings, from the `livekit`, `groq`, `agent` and `shared` sections of
    application.yml (flattened: `groq.api_key` -> `groq_api_key`). Environment variables with
    the same upper-case names override the file."""

    model_config = SettingsConfigDict(extra="ignore")

    # livekit: (not needed for `console` mode)
    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None

    # groq:
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    groq_temperature: float = 0.6
    groq_max_completion_tokens: int = 300
    # Only for reasoning models such as openai/gpt-oss-120b: "low" | "medium" | "high".
    groq_reasoning_effort: str | None = None

    # agent:
    models_url: str = "http://localhost:9000"
    stt_timeout_s: float = 10.0
    tts_timeout_s: float = 15.0
    min_endpointing_delay: float = 0.6
    max_endpointing_delay: float = 3.0
    max_call_duration_s: float = 15 * 60

    # shared: (must match the model server)
    tts_sr: int = 22050
    models_api_key: str | None = None

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        yaml_source = YamlSectionsSource(
            settings_cls,
            {"livekit": "livekit_", "groq": "groq_", "agent": "", "shared": ""},
        )
        return init_settings, env_settings, yaml_source

    def require(self, *fields: str) -> None:
        missing = [f for f in fields if not getattr(self, f)]
        if missing:
            keys = ", ".join(f.replace("_", ".", 1) for f in missing)
            raise MissingSettingError(
                f"missing {keys} in {config_path()}: replace the YOUR_... placeholders "
                "(template: application.example.yml)"
            )


# Modes that connect to a LiveKit server (console runs locally without one).
_LIVEKIT_MODES = {"dev", "start", "connect"}
_RUN_MODES = {"console", *_LIVEKIT_MODES}
# LiveKit's CLI flags win over application.yml, so a flag satisfies the requirement.
_LIVEKIT_FLAGS = {
    "livekit_url": "--url",
    "livekit_api_key": "--api-key",
    "livekit_api_secret": "--api-secret",
}


def required_settings(argv: list[str]) -> list[str]:
    """Settings that must be set before running `python -m agent <argv>`."""
    command = argv[0] if argv else ""
    if command not in _RUN_MODES:
        return []  # --help, download-files, ...
    required = ["groq_api_key"]
    if command in _LIVEKIT_MODES:
        for field, flag in _LIVEKIT_FLAGS.items():
            if not any(arg == flag or arg.startswith(f"{flag}=") for arg in argv[1:]):
                required.append(field)
    return required


@lru_cache
def get_agent_settings() -> AgentSettings:
    return AgentSettings()
