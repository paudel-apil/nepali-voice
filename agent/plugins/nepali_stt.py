"""LiveKit STT plugin for the Nepali ASR model server (non-streaming).

Wrap it in `stt.StreamAdapter(stt=NepaliSTT(...), vad=vad)` so VAD cuts the caller's audio into
utterances and each one is sent to `POST /v1/asr/transcribe`.
"""

import httpx
import numpy as np
from livekit import rtc
from livekit.agents import (
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    stt,
)
from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import AudioBuffer, shortuuid

LANGUAGE = "ne"


def _mono_pcm16(frame: rtc.AudioFrame) -> bytes:
    """Interleaved int16 frame -> mono int16 bytes (the server expects one channel)."""
    if frame.num_channels == 1:
        return bytes(frame.data)
    samples = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
    return samples.mean(axis=1).astype(np.int16).tobytes()


class NepaliSTT(stt.STT):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        headers = {"X-API-Key": api_key} if api_key else {}
        # Per-request timeouts come from LiveKit's conn_options (AgentSession conn_options).
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), headers=headers)

    @property
    def model(self) -> str:
        return "indicconformer-ne"

    @property
    def provider(self) -> str:
        return "nepali-voice"

    async def _recognize_impl(
        self,
        buffer: AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions,
    ) -> stt.SpeechEvent:
        frame = rtc.combine_audio_frames(buffer)
        request_id = shortuuid()
        try:
            resp = await self._client.post(
                "/v1/asr/transcribe",
                params={"sr": frame.sample_rate},
                content=_mono_pcm16(frame),
                headers={"Content-Type": "application/octet-stream"},
                timeout=conn_options.timeout,
            )
        except httpx.TimeoutException as e:
            raise APITimeoutError() from e
        except httpx.HTTPError as e:
            raise APIConnectionError(f"ASR server unreachable: {e}") from e
        if resp.status_code != 200:
            raise APIStatusError(
                f"ASR server error: {resp.text}",
                status_code=resp.status_code,
                request_id=request_id,
                body=resp.text,
            )
        text = resp.json().get("text", "")
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            request_id=request_id,
            alternatives=[stt.SpeechData(language=LANGUAGE, text=text)],
        )

    async def aclose(self) -> None:
        await self._client.aclose()
        await super().aclose()
