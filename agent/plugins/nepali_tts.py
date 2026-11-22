"""LiveKit TTS plugin for the Nepali TTS model server (non-streaming, one request per sentence).

LiveKit wraps non-streaming TTS in a sentence tokenizer automatically, so streamed LLM text is
synthesized sentence by sentence via `POST /v1/tts/synthesize`.
"""

from collections.abc import Callable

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

from common.voices import parse_voice


class NepaliTTS(tts.TTS):
    def __init__(
        self,
        *,
        base_url: str,
        sample_rate: int,
        api_key: str | None = None,
        voice: Callable[[], str | None] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """`voice` is called before each sentence; None (or returning None) lets the model
        server use its default voice (model_server.tts_voice)."""
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )
        headers = {"X-API-Key": api_key} if api_key else {}
        # Per-request timeouts come from LiveKit's conn_options (AgentSession conn_options).
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), headers=headers)
        self._voice = voice

    def current_voice(self) -> str | None:
        return parse_voice(self._voice()) if self._voice else None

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
        output_emitter.initialize(
            request_id=request_id,
            sample_rate=tts_.sample_rate,
            num_channels=1,
            mime_type="audio/pcm",
        )
        # LiveKit treats a synthesis that yields no audio as an error and retries it, so text
        # with nothing to say (an emoji, stray markdown) becomes a short silence instead.
        if not has_speakable_text(self.input_text):
            output_emitter.push(_silence(tts_.sample_rate))
            output_emitter.flush()
            return
        body = {"text": self.input_text}
        if voice := tts_.current_voice():
            body["voice"] = voice
        pushed = 0
        try:
            async with tts_._client.stream(
                "POST",
                "/v1/tts/synthesize",
                json=body,
                timeout=self._conn_options.timeout,  # from the session's tts_conn_options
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
                async for chunk in resp.aiter_bytes():
                    pushed += len(chunk)
                    output_emitter.push(chunk)
        except httpx.TimeoutException as e:
            raise APITimeoutError() from e
        except httpx.HTTPError as e:
            raise APIConnectionError(f"TTS server unreachable: {e}") from e
        if pushed == 0:  # the server found nothing speakable after its own sanitizing
            output_emitter.push(_silence(tts_.sample_rate))
        output_emitter.flush()


def has_speakable_text(text: str) -> bool:
    """True if the text contains any letter or digit (Devanagari consonants/vowels included)."""
    return any(ch.isalnum() for ch in text)


def _silence(sample_rate: int, seconds: float = 0.05) -> bytes:
    return b"\x00\x00" * int(sample_rate * seconds)
