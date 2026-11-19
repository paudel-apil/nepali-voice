from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.dependencies import SettingsDep
from app.ml.registry import registry

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(settings: SettingsDep) -> JSONResponse:
    body = {"status": "ready" if registry.ready else "loading", "tts_sr": settings.tts_sr}
    return JSONResponse(body, status_code=200 if registry.ready else 503)
