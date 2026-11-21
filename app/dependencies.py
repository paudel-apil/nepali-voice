import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.config import Settings, get_settings
from app.ml.registry import registry
from app.services.asr_service import AsrService
from app.services.tts_service import TtsService

SettingsDep = Annotated[Settings, Depends(get_settings)]


def require_api_key(
    settings: SettingsDep, x_api_key: Annotated[str | None, Header()] = None
) -> None:
    expected = settings.models_api_key
    # Compare bytes: compare_digest raises TypeError on non-ASCII str (headers decode as latin-1).
    if expected and not (
        x_api_key and secrets.compare_digest(x_api_key.encode(), expected.encode())
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing or invalid X-API-Key")


def get_asr_service(settings: SettingsDep) -> AsrService:
    return AsrService(registry.get_asr(), settings)


def get_tts_service(settings: SettingsDep) -> TtsService:
    return TtsService(registry.get_tts(), settings)
