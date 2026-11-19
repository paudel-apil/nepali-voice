"""LiveKit agent worker: Silero VAD -> Nepali ASR -> Claude -> Nepali TTS."""

import asyncio
import logging

from dotenv import load_dotenv
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, stt
from livekit.plugins import silero

from agent.config import PROJECT_ROOT, get_agent_settings
from agent.plugins.claude_llm import VoiceClaudeLLM
from agent.plugins.nepali_stt import NepaliSTT
from agent.plugins.nepali_tts import NepaliTTS
from agent.prompts import GREETING_INSTRUCTIONS, INSTRUCTIONS

load_dotenv(PROJECT_ROOT / ".env.local")
logger = logging.getLogger("nepali-agent")


def prewarm(proc: JobProcess) -> None:
    # Load VAD once per worker process, not per call.
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    settings = get_agent_settings()
    vad = ctx.proc.userdata["vad"]

    session = AgentSession(
        vad=vad,
        # The ASR is non-streaming: VAD segments the audio and each utterance is sent whole.
        stt=stt.StreamAdapter(
            stt=NepaliSTT(
                base_url=settings.models_url,
                api_key=settings.models_api_key,
                timeout_s=settings.stt_timeout_s,
            ),
            vad=vad,
        ),
        llm=VoiceClaudeLLM(
            model=settings.llm_model,
            effort=settings.llm_effort,
            max_tokens=settings.llm_max_tokens,
        ),
        tts=NepaliTTS(
            base_url=settings.models_url,
            sample_rate=settings.tts_sr,
            api_key=settings.models_api_key,
            timeout_s=settings.tts_timeout_s,
        ),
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
    ctx.add_shutdown_callback(lambda: _cancel(limit_task))

    await session.generate_reply(instructions=GREETING_INSTRUCTIONS)


async def _cancel(task: asyncio.Task) -> None:
    task.cancel()
