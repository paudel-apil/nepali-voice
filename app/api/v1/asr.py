from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.dependencies import get_asr_service
from app.schemas.asr import TranscriptionResponse
from app.services.asr_service import AsrService

router = APIRouter(prefix="/asr", tags=["asr"])


@router.post(
    "/transcribe",
    response_model=TranscriptionResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def transcribe(
    request: Request,
    service: Annotated[AsrService, Depends(get_asr_service)],
    sr: Annotated[int, Query(description="Sample rate of the PCM body, e.g. 16000 or 48000")],
) -> TranscriptionResponse:
    """Body: raw little-endian 16-bit mono PCM. Resampled to the ASR rate on the server."""
    body = await request.body()
    return TranscriptionResponse(text=await service.transcribe_pcm16(body, sr))
