from unittest.mock import patch

from livekit.plugins import anthropic

from agent.plugins.claude_llm import VoiceClaudeLLM


def _captured_extra(llm: VoiceClaudeLLM, **chat_kwargs) -> dict:
    with patch.object(anthropic.LLM, "chat", autospec=True) as parent_chat:
        llm.chat(chat_ctx=None, **chat_kwargs)
    return parent_chat.call_args.kwargs["extra_kwargs"]


def test_injects_effort():
    llm = VoiceClaudeLLM(model="claude-opus-5-5", effort="low", api_key="x")
    assert _captured_extra(llm) == {"output_config": {"effort": "low"}}


def test_keeps_caller_extra_kwargs_and_explicit_effort():
    llm = VoiceClaudeLLM(model="claude-opus-5-5", effort="low", api_key="x")
    extra = _captured_extra(
        llm, extra_kwargs={"metadata": {"user_id": "u"}, "output_config": {"effort": "high"}}
    )
    assert extra == {"metadata": {"user_id": "u"}, "output_config": {"effort": "high"}}
