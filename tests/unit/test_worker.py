from livekit.agents.utils import is_given
from livekit.plugins import groq

from agent.config import AgentSettings
from agent.worker import build_llm, build_server


def test_build_llm_uses_groq_settings():
    llm = build_llm(AgentSettings(groq_api_key="gsk_x", groq_model="qwen/qwen3-32b"))
    assert isinstance(llm, groq.LLM)
    assert llm.model == "qwen/qwen3-32b"


def test_reasoning_effort_only_sent_when_configured():
    plain = build_llm(AgentSettings(groq_api_key="gsk_x"))
    reasoning = build_llm(
        AgentSettings(
            groq_api_key="gsk_x", groq_model="openai/gpt-oss-120b", groq_reasoning_effort="low"
        )
    )
    assert not is_given(plain._opts.reasoning_effort)
    assert reasoning._opts.reasoning_effort == "low"


def test_server_takes_livekit_credentials_from_settings(monkeypatch):
    for var in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        monkeypatch.delenv(var, raising=False)
    server = build_server(
        AgentSettings(
            livekit_url="wss://x.livekit.cloud", livekit_api_key="APIk", livekit_api_secret="s"
        )
    )
    assert (server._ws_url, server._api_key, server._api_secret) == (
        "wss://x.livekit.cloud",
        "APIk",
        "s",
    )


def test_session_conn_options_use_configured_timeouts():
    from agent.worker import build_conn_options

    opts = build_conn_options(AgentSettings(stt_timeout_s=7, tts_timeout_s=15))
    assert opts.stt_conn_options.timeout == 7
    assert opts.tts_conn_options.timeout == 15


async def test_plugins_are_closed_on_shutdown():
    from agent.worker import close_on_shutdown

    class FakeCtx:
        def __init__(self):
            self.callbacks = []

        def add_shutdown_callback(self, cb):
            self.callbacks.append(cb)

    class FakePlugin:
        closed = False

        async def aclose(self):
            self.closed = True

    class FailingPlugin:
        async def aclose(self):
            raise RuntimeError("already closed")

    ctx, a, b = FakeCtx(), FakePlugin(), FakePlugin()
    close_on_shutdown(ctx, a, FailingPlugin(), b)
    assert len(ctx.callbacks) == 1
    await ctx.callbacks[0]()
    assert a.closed and b.closed  # one failing plugin does not stop the others


def test_caller_voice_reads_the_callers_attribute():
    from types import SimpleNamespace

    from agent.worker import caller_voice

    def room(*attrs):
        return SimpleNamespace(
            remote_participants={str(i): SimpleNamespace(attributes=a) for i, a in enumerate(attrs)}
        )

    assert caller_voice(room({"voice": "male"})) == "male"
    assert caller_voice(room({}, {"voice": "female"})) == "female"
    assert caller_voice(room({"sip.phoneNumber": "+977"})) is None  # phone caller: default
    assert caller_voice(room({"voice": "robot"})) is None
    assert caller_voice(room()) is None
