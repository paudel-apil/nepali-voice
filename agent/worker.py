"""LiveKit agent worker: Silero VAD -> Nepali ASR -> Groq LLM -> Nepali TTS."""

import asyncio
import logging

from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    APIConnectOptions,
    JobContext,
    JobProcess,
    stt,
)
from livekit.agents.types import NOT_GIVEN
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import groq, silero

from agent.config import AgentSettings, get_agent_settings
from agent.plugins.nepali_stt import NepaliSTT
from agent.plugins.nepali_tts import NepaliTTS
from agent.prompts import GREETING_INSTRUCTIONS, INSTRUCTIONS
from common.voices import VOICE_ATTRIBUTE, parse_voice

logger = logging.getLogger("nepali-agent")


def prewarm(proc: JobProcess) -> None:
    # Load VAD once per worker process, not per call.
    proc.userdata["vad"] = silero.VAD.load()


def build_llm(settings: AgentSettings) -> groq.LLM:
    return groq.LLM(
        model=settings.groq_model,
        api_key=settings.groq_api_key,
        temperature=settings.groq_temperature,
        max_completion_tokens=settings.groq_max_completion_tokens,
        reasoning_effort=settings.groq_reasoning_effort or NOT_GIVEN,
    )


def build_server(settings: AgentSettings) -> AgentServer:
    # LiveKit credentials come from application.yml (CLI flags / LIVEKIT_* env vars still win).
    return AgentServer(
        setup_fnc=prewarm,
        ws_url=settings.livekit_url,
        api_key=settings.livekit_api_key,
        api_secret=settings.livekit_api_secret,
    )


def build_conn_options(settings: AgentSettings) -> SessionConnectOptions:
    # The plugins use these per-request timeouts; LiveKit's default (10 s) applies otherwise.
    return SessionConnectOptions(
        stt_conn_options=APIConnectOptions(timeout=settings.stt_timeout_s),
        tts_conn_options=APIConnectOptions(timeout=settings.tts_timeout_s),
    )


def close_on_shutdown(ctx: JobContext, *plugins: NepaliSTT | NepaliTTS) -> None:
    """AgentSession does not close the STT/TTS it was given; close their HTTP clients."""

    async def _close() -> None:
        await asyncio.gather(*(p.aclose() for p in plugins), return_exceptions=True)

    ctx.add_shutdown_callback(_close)


def caller_voice(room: rtc.Room) -> str | None:
    """The voice the browser caller picked (participant attribute set by the call page).
    Phone (SIP) callers have none, so the model server's default voice is used."""
    for participant in room.remote_participants.values():
        if voice := parse_voice(participant.attributes.get(VOICE_ATTRIBUTE)):
            return voice
    return None


server = build_server(get_agent_settings())


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    settings = get_agent_settings()
    vad = ctx.proc.userdata["vad"]
    nepali_stt = NepaliSTT(base_url=settings.models_url, api_key=settings.models_api_key)
    nepali_tts = NepaliTTS(
        base_url=settings.models_url,
        sample_rate=settings.tts_sr,
        api_key=settings.models_api_key,
        # Read before every sentence, so a voice change on the call page applies mid-call.
        voice=lambda: caller_voice(ctx.room),
    )
    close_on_shutdown(ctx, nepali_stt, nepali_tts)

    session = AgentSession(
        vad=vad,
        # The ASR is non-streaming: VAD segments the audio and each utterance is sent whole.
        stt=stt.StreamAdapter(stt=nepali_stt, vad=vad),
        llm=build_llm(settings),
        tts=nepali_tts,
        conn_options=build_conn_options(settings),
        turn_handling={
            # LiveKit's turn-detector model has no Nepali support; end turns on VAD silence.
            "turn_detection": "vad",
            "endpointing": {
                "min_delay": settings.min_endpointing_delay,
                "max_delay": settings.max_endpointing_delay,
            },
            "interruption": {"enabled": True},
            "preemptive_generation": {"enabled": True},
        },
    )

    await session.start(room=ctx.room, agent=Agent(instructions=INSTRUCTIONS))

    # Hard cap on call length so a stuck or abusive call cannot run up costs.
    async def _hang_up_after_limit() -> None:
        await asyncio.sleep(settings.max_call_duration_s)
        logger.info("max call duration reached; closing session")
        await session.aclose()
        ctx.shutdown(reason="max call duration")

    limit_task = asyncio.create_task(_hang_up_after_limit())

    async def _cancel_limit() -> None:
        limit_task.cancel()

    ctx.add_shutdown_callback(_cancel_limit)

    await session.generate_reply(instructions=GREETING_INSTRUCTIONS)
