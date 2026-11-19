from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.exceptions import PayloadTooLargeError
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
    service.validate_sample_rate(sr)
    body = await _read_body(request, service.max_body_bytes(sr))
    return TranscriptionResponse(text=await service.transcribe_pcm16(body, sr))


async def _read_body(request: Request, max_bytes: int) -> bytes:
    """Read the body, refusing it as soon as it exceeds max_bytes (header or actual size)."""
    too_large = PayloadTooLargeError(f"audio body larger than {max_bytes} bytes")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise too_large
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)
