from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.dependencies import SettingsDep, get_tts_service
from app.schemas.tts import SynthesisRequest
from app.services.tts_service import TtsService

router = APIRouter(prefix="/tts", tags=["tts"])


@router.post(
    "/synthesize",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def synthesize(
    body: SynthesisRequest,
    service: Annotated[TtsService, Depends(get_tts_service)],
    settings: SettingsDep,
) -> Response:
    """Returns raw little-endian 16-bit mono PCM at TTS_SR (see the X-Sample-Rate header)."""
    pcm = await service.synthesize_pcm16(body.text, voice=body.voice)
    return Response(
        content=pcm,
        media_type="application/octet-stream",
        headers={"X-Sample-Rate": str(settings.tts_sr)},
    )
