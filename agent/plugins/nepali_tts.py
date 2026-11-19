"""LiveKit TTS plugin for the Nepali TTS model server (non-streaming, one request per sentence).

LiveKit wraps non-streaming TTS in a sentence tokenizer automatically, so streamed LLM text is
synthesized sentence by sentence via `POST /v1/tts/synthesize`.
"""

import httpx
from livekit.agents import (
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    tts,
)
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from livekit.agents.utils import shortuuid


class NepaliTTS(tts.TTS):
    def __init__(
        self,
        *,
        base_url: str,
        sample_rate: int,
        api_key: str | None = None,
        timeout_s: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s
        )

    @property
    def model(self) -> str:
        return "matcha-tts-ne"

    @property
    def provider(self) -> str:
        return "nepali-voice"

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> "NepaliChunkedStream":
        return NepaliChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    async def aclose(self) -> None:
        await self._client.aclose()


class NepaliChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: NepaliTTS, input_text: str, conn_options: APIConnectOptions):
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._nepali_tts = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        tts_ = self._nepali_tts
        request_id = shortuuid()
        try:
            async with tts_._client.stream(
                "POST",
                "/v1/tts/synthesize",
                json={"text": self.input_text},
                timeout=self._conn_options.timeout,
            ) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode(errors="replace")
                    raise APIStatusError(
                        f"TTS server error: {body}",
                        status_code=resp.status_code,
                        request_id=request_id,
                        body=body,
                    )
                server_sr = resp.headers.get("X-Sample-Rate")
                if server_sr and int(server_sr) != tts_.sample_rate:
                    raise APIStatusError(
                        f"TTS server returns {server_sr} Hz but agent TTS_SR={tts_.sample_rate}; "
                        "set the same TTS_SR on both sides",
                        status_code=500,
                        request_id=request_id,
                        retryable=False,
                    )
                output_emitter.initialize(
                    request_id=request_id,
                    sample_rate=tts_.sample_rate,
                    num_channels=1,
                    mime_type="audio/pcm",
                )
                async for chunk in resp.aiter_bytes():
                    output_emitter.push(chunk)
                output_emitter.flush()
        except httpx.TimeoutException as e:
            raise APITimeoutError() from e
        except httpx.HTTPError as e:
            raise APIConnectionError(f"TTS server unreachable: {e}") from e
