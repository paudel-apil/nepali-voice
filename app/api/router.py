from fastapi import APIRouter, Depends

from app.api.v1 import asr, health, tts
from app.dependencies import require_api_key

api_router = APIRouter()

v1 = APIRouter(prefix="/v1")
v1.include_router(health.router)
v1.include_router(asr.router, dependencies=[Depends(require_api_key)])
v1.include_router(tts.router, dependencies=[Depends(require_api_key)])

api_router.include_router(v1)
