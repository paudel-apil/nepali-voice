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
