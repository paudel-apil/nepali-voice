from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from common.yaml_config import YamlSectionsSource


class WebSettings(BaseSettings):
    """Browser frontend settings, from the `livekit` and `web` sections of application.yml
    (flattened: `livekit.url` -> `livekit_url`, `web.port` -> `web_port`). Environment variables
    with the same upper-case names override the file."""

    model_config = SettingsConfigDict(extra="ignore")

    # livekit: (the same project the agent worker registers with)
    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None

    # web:
    web_host: str = "127.0.0.1"
    web_port: int = 8080
    web_room_prefix: str = "web-"
    web_token_ttl_s: int = 15 * 60
    # Optional shared passcode; when set, POST /api/token requires it.
    web_access_code: str | None = None
    # Public hostname for the Oracle deployment; read by scripts/deploy_oracle.sh for Caddy.
    web_public_domain: str | None = None
    # Comma-separated URLs that must all answer 200 for GET /api/ready (the AWS wake page waits
    # for it): the agent worker's health (200 once registered with LiveKit) and the model
    # server's /v1/health (200 once loaded). After a reboot Docker starts every container at
    # once, so neither implies the other. Set by docker/compose.oracle.yml; unset = always ready.
    web_ready_urls: str | None = None

    @property
    def ready_urls(self) -> list[str]:
        return [url.strip() for url in (self.web_ready_urls or "").split(",") if url.strip()]

    @field_validator("web_access_code", mode="before")
    @classmethod
    def _access_code_must_be_text(cls, value: object) -> object:
        # YAML reads `access_code: 1234` as an int and `0123` as octal 83: refuse rather than
        # silently expecting a different code.
        if isinstance(value, int | float):
            raise ValueError('quote it in application.yml, e.g. access_code: "1234"')
        return value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        yaml_source = YamlSectionsSource(settings_cls, {"livekit": "livekit_", "web": "web_"})
        return init_settings, env_settings, yaml_source

    @property
    def livekit_configured(self) -> bool:
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)


@lru_cache
def get_web_settings() -> WebSettings:
    return WebSettings()
